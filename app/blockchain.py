"""A real, deliberately ephemeral local EVM, using unlocked test accounts."""
import json
from pathlib import Path
from threading import RLock

from eth_tester import EthereumTester, PyEVMBackend
from web3 import Web3, EthereumTesterProvider

ROOT = Path(__file__).resolve().parents[1]
ZERO = '0x' + '0' * 40


class Chain:
    def __init__(self):
        self.lock = RLock()
        self.web3 = Web3(EthereumTesterProvider(EthereumTester(PyEVMBackend())))
        self.accounts = [
            {'id': 'admin', 'name': 'Администратор', 'role': 'admin'},
            {'id': 'store-a', 'name': 'Книжный магазин', 'role': 'store'},
            {'id': 'store-b', 'name': 'Кофейня', 'role': 'store'},
            {'id': 'buyer-a', 'name': 'Покупатель 1', 'role': 'buyer'},
            {'id': 'buyer-b', 'name': 'Покупатель 2', 'role': 'buyer'},
            {'id': 'outsider', 'name': 'Тестовый магазин', 'role': 'outsider'},
        ]
        for a, address in zip(self.accounts, self.web3.eth.accounts):
            a['address'] = address
        self.by_id = {a['id']: a for a in self.accounts}
        program_artifact = json.loads((ROOT / 'artifacts/LoyaltyProgram.json').read_text())
        token_artifact = json.loads((ROOT / 'artifacts/LoyaltyToken.json').read_text())
        factory = self.web3.eth.contract(abi=program_artifact['abi'], bytecode=program_artifact['bytecode'])
        tx_hash = factory.constructor().transact({'from': self.account('admin')})
        receipt = self.web3.eth.wait_for_transaction_receipt(tx_hash)
        self.program = self.web3.eth.contract(address=receipt.contractAddress, abi=program_artifact['abi'])
        self.token = self.web3.eth.contract(address=self.program.functions.token().call(), abi=token_artifact['abi'])
        self.deployment_hash = Web3.to_hex(tx_hash)
        for store in ('store-a', 'store-b'):
            self.send(self.program.functions.setStore(self.account(store), True), 'admin')

    def account(self, account_id):
        if account_id not in self.by_id:
            raise ValueError('Неизвестная тестовая учётная запись')
        return self.by_id[account_id]['address']

    @staticmethod
    def identifier(value):
        return Web3.keccak(text=value)

    def send(self, function, actor):
        with self.lock:
            tx_hash = function.transact({'from': self.account(actor)})
            receipt = self.web3.eth.wait_for_transaction_receipt(tx_hash)
            if receipt.status != 1:
                raise ValueError('Транзакция отклонена EVM')
            return self.transaction(Web3.to_hex(tx_hash))

    def transaction(self, tx_hash):
        with self.lock:
            tx = self.web3.eth.get_transaction(tx_hash)
            r = self.web3.eth.get_transaction_receipt(tx_hash)
            block = self.web3.eth.get_block(r.blockNumber)
            contract = self.token if tx.to == self.token.address else self.program
            try:
                fn, args = contract.decode_function_input(tx.input)
                method = fn.fn_name
                arguments = {k: Web3.to_hex(v) if isinstance(v, bytes) else v for k, v in args.items()}
            except ValueError:
                method, arguments = 'constructor', {}
            return {'hash': Web3.to_hex(r.transactionHash), 'block': r.blockNumber,
                    'gasUsed': r.gasUsed, 'status': r.status, 'from': tx['from'],
                    'to': tx.to or r.contractAddress, 'timestamp': block.timestamp,
                    'method': method, 'arguments': arguments}

    def state(self):
        with self.lock:
            accounts = []
            for a in self.accounts:
                accounts.append({**a, 'balance': self.token.functions.balanceOf(a['address']).call(),
                    'allowance': self.token.functions.allowance(a['address'], self.program.address).call(),
                    'enabled': self.program.functions.stores(a['address']).call()})
            history = []
            event_specs = [(self.program.events.Rewarded, 'reward'),
                           (self.program.events.Redeemed, 'redeem'),
                           (self.token.events.Transfer, 'transfer'),
                           (self.token.events.Approval, 'approve'),
                           (self.program.events.StoreStatusChanged, 'store')]
            for event, kind in event_specs:
                for log in event().get_logs(from_block=0, to_block='latest'):
                    args = dict(log.args)
                    if kind == 'transfer' and (args['from'] == ZERO or args['to'] == ZERO):
                        continue  # The corresponding business event already describes mint/burn.
                    args = {k: Web3.to_hex(v) if isinstance(v, bytes) else v for k, v in args.items()}
                    history.append({'kind': kind, 'block': log.blockNumber, 'index': log.logIndex,
                                    'hash': Web3.to_hex(log.transactionHash), 'arguments': args})
            history.sort(key=lambda h: (h['block'], h['index']), reverse=True)
            return {'accounts': accounts, 'programAddress': self.program.address,
                    'tokenAddress': self.token.address, 'deploymentHash': self.deployment_hash,
                    'chainId': self.web3.eth.chain_id, 'block': self.web3.eth.block_number,
                    'totalSupply': self.token.functions.totalSupply().call(),
                    'cap': self.token.functions.CAP().call(),
                    'totalIssued': self.program.functions.totalIssued().call(),
                    'totalRedeemed': self.program.functions.totalRedeemed().call(),
                    'history': history}
