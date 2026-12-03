from concurrent.futures import ThreadPoolExecutor

import pytest
from eth_tester.exceptions import TransactionFailed
from fastapi.testclient import TestClient

from app.blockchain import Chain, ZERO
from app.main import create_app


@pytest.fixture
def chain():
    return Chain()


def reward(c, points=100, store='store-a', identifier='P-1', buyer='buyer-a'):
    return c.send(c.program.functions.reward(c.account(buyer), c.identifier(identifier), points * 2000), store)


def approve(c, points=40, buyer='buyer-a'):
    return c.send(c.token.functions.approve(c.program.address, points), buyer)


def redeem(c, points=40, store='store-b', identifier='O-1', buyer='buyer-a'):
    return c.send(c.program.functions.redeem(c.account(store), c.identifier(identifier), points), buyer)


def balance(c, account='buyer-a'):
    return c.token.functions.balanceOf(c.account(account)).call()


def test_deployment_and_erc20_properties(chain):
    assert chain.program.functions.owner().call() == chain.account('admin')
    assert chain.token.functions.controller().call() == chain.program.address
    assert chain.token.functions.decimals().call() == 0
    assert chain.token.functions.symbol().call() == 'PLT'
    assert chain.token.functions.totalSupply().call() == 0
    assert chain.program.functions.stores(chain.account('store-a')).call()


def test_cross_partner_reward_approve_redeem(chain):
    tx = reward(chain)
    assert tx['status'] == 1 and tx['method'] == 'reward' and tx['gasUsed'] > 0
    assert balance(chain) == 100
    approve(chain)
    assert balance(chain) == 100  # Approval does not move funds.
    redeem(chain)
    assert balance(chain) == 60
    assert chain.token.functions.totalSupply().call() == 60
    assert chain.token.functions.allowance(chain.account('buyer-a'), chain.program.address).call() == 0
    assert chain.program.functions.totalIssued().call() == 100
    assert chain.program.functions.totalRedeemed().call() == 40
    assert {'reward', 'redeem', 'approve'} <= {e['kind'] for e in chain.state()['history']}


def test_rounding_down(chain):
    chain.send(chain.program.functions.reward(chain.account('buyer-a'), chain.identifier('fraction'), 3999), 'store-a')
    assert balance(chain) == 1


@pytest.mark.parametrize('actor', ['buyer-a', 'outsider', 'admin'])
def test_unregistered_actor_cannot_reward(chain, actor):
    with pytest.raises(TransactionFailed, match='Store disabled'):
        reward(chain, store=actor)
    assert balance(chain) == 0


def test_duplicate_reward_and_same_id_in_another_store(chain):
    reward(chain)
    with pytest.raises(TransactionFailed, match='already rewarded'):
        reward(chain)
    reward(chain, store='store-b')
    assert balance(chain) == 200


def test_approval_required_and_failed_redemption_not_marked(chain):
    reward(chain)
    with pytest.raises(TransactionFailed):
        redeem(chain)
    assert balance(chain) == 100 and chain.program.functions.totalRedeemed().call() == 0
    key = chain.program.functions.redemptionKey(chain.account('buyer-a'), chain.account('store-b'), chain.identifier('O-1')).call()
    assert not chain.program.functions.redeemedOrders(key).call()
    approve(chain)
    redeem(chain)  # Failed attempt did not consume the order ID.
    assert balance(chain) == 60


def test_insufficient_balance_rolls_back_allowance_and_order(chain):
    reward(chain)
    approve(chain, 200)
    with pytest.raises(TransactionFailed):
        redeem(chain, 101)
    assert balance(chain) == 100
    assert chain.token.functions.allowance(chain.account('buyer-a'), chain.program.address).call() == 200
    redeem(chain, 100)
    assert balance(chain) == 0


def test_revoked_approval_blocks_redemption(chain):
    reward(chain)
    approve(chain)
    approve(chain, 0)
    with pytest.raises(TransactionFailed):
        redeem(chain)


def test_duplicate_redemption(chain):
    reward(chain)
    approve(chain, 100)
    redeem(chain)
    with pytest.raises(TransactionFailed, match='already redeemed'):
        redeem(chain)
    assert balance(chain) == 60


def test_transfer_and_supply_invariant(chain):
    reward(chain)
    chain.send(chain.token.functions.transfer(chain.account('buyer-b'), 10), 'buyer-a')
    assert balance(chain) == 90 and balance(chain, 'buyer-b') == 10
    assert chain.token.functions.totalSupply().call() == 100
    with pytest.raises(TransactionFailed):
        chain.send(chain.token.functions.transfer(chain.account('buyer-b'), 91), 'buyer-a')


def test_store_management_and_disabled_store(chain):
    with pytest.raises(TransactionFailed, match='Owner only'):
        chain.send(chain.program.functions.setStore(chain.account('outsider'), True), 'buyer-a')
    reward(chain)
    approve(chain)
    chain.send(chain.program.functions.setStore(chain.account('store-a'), False), 'admin')
    with pytest.raises(TransactionFailed, match='Store disabled'):
        reward(chain, identifier='second')
    with pytest.raises(TransactionFailed, match='Store disabled'):
        redeem(chain, store='store-a')
    chain.send(chain.program.functions.setStore(chain.account('outsider'), True), 'admin')
    reward(chain, store='outsider', identifier='new-store')
    assert balance(chain) == 200


def test_direct_mint_and_burn_are_restricted(chain):
    for actor in ['admin', 'store-a', 'buyer-a']:
        with pytest.raises(TransactionFailed, match='Controller only'):
            chain.send(chain.token.functions.mint(chain.account('buyer-a'), 100), actor)
        with pytest.raises(TransactionFailed, match='Controller only'):
            chain.send(chain.token.functions.burnApproved(chain.account('buyer-a'), 100), actor)


@pytest.mark.parametrize('amount', [0, 1999, 20_000_001])
def test_purchase_amount_bounds(chain, amount):
    with pytest.raises(TransactionFailed):
        chain.send(chain.program.functions.reward(chain.account('buyer-a'), chain.identifier('bad'), amount), 'store-a')
    assert balance(chain) == 0


def test_empty_identifiers_zero_addresses_zero_redemption(chain):
    with pytest.raises(TransactionFailed, match='Zero customer'):
        chain.send(chain.program.functions.reward(ZERO, chain.identifier('id'), 2000), 'store-a')
    with pytest.raises(TransactionFailed, match='Empty purchase'):
        chain.send(chain.program.functions.reward(chain.account('buyer-a'), b'\0' * 32, 2000), 'store-a')
    with pytest.raises(TransactionFailed, match='Empty order'):
        chain.send(chain.program.functions.redeem(chain.account('store-a'), b'\0' * 32, 1), 'buyer-a')
    with pytest.raises(TransactionFailed, match='Invalid points'):
        redeem(chain, 0)
    with pytest.raises(TransactionFailed, match='Zero store'):
        chain.send(chain.program.functions.setStore(ZERO, True), 'admin')


def test_cap_and_capacity_after_burn(chain):
    for i in range(100):
        reward(chain, points=10_000, identifier=f'CAP-{i}')
    assert chain.token.functions.totalSupply().call() == 1_000_000
    with pytest.raises(TransactionFailed, match='Supply cap exceeded'):
        reward(chain, points=1, identifier='above-cap')
    assert chain.program.functions.totalIssued().call() == 1_000_000
    approve(chain, 1)
    redeem(chain, 1)
    reward(chain, points=1, identifier='above-cap')
    assert chain.token.functions.totalSupply().call() == 1_000_000
    assert chain.program.functions.totalIssued().call() == 1_000_001


def test_concurrent_duplicate_submission(chain):
    def submit(_):
        try:
            reward(chain)
            return True
        except TransactionFailed:
            return False
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(submit, range(2))) == [False, True]
    assert balance(chain) == 100


def test_api_workflow_and_validation(chain):
    client = TestClient(create_app(chain))
    assert client.get('/').status_code == 200
    payload = {'store': 'store-a', 'customer': 'buyer-a', 'purchase_id': 'API-1', 'rubles': '2000,00'}
    response = client.post('/api/reward', json=payload)
    assert response.status_code == 200, response.text
    tx = response.json()
    assert client.get('/api/transactions/' + tx['hash']).json()['arguments']['amountKopeks'] == 200_000
    assert client.post('/api/reward', json=payload).status_code == 400
    assert client.post('/api/approve', json={'buyer': 'buyer-a', 'points': 40}).status_code == 200
    assert client.post('/api/redeem', json={'buyer': 'buyer-a', 'store': 'store-b', 'order_id': 'API-O-1', 'points': 40}).status_code == 200
    assert client.get('/api/state').json()['totalSupply'] == 60
    for bad in ['nan', 'Infinity', '1.001', '-1', '200001']:
        assert client.post('/api/reward', json={**payload, 'purchase_id': bad, 'rubles': bad}).status_code == 400
    assert client.post('/api/approve', json={'buyer': 'buyer-a', 'points': 1.5}).status_code == 422
    assert client.post('/api/reward', json={**payload, 'purchase_id': '   '}).status_code == 422
    assert client.post('/api/reward', json={**payload, 'store': 'missing'}).status_code == 400
    assert client.get('/api/transactions/0x'+'f'*64).status_code == 404


def test_new_chain_has_no_persistent_balances(chain):
    reward(chain)
    fresh = Chain()
    assert balance(fresh) == 0 and fresh.state()['totalSupply'] == 0
