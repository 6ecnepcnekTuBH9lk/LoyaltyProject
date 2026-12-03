from decimal import Decimal, InvalidOperation
import logging
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from eth_tester.exceptions import TransactionFailed
from web3.exceptions import ContractLogicError, TransactionNotFound

from .blockchain import Chain, ROOT


class RewardRequest(BaseModel):
    store: str
    customer: str
    purchase_id: str = Field(min_length=1, max_length=80, pattern=r'^\S.*$')
    rubles: str = Field(min_length=1, max_length=20)


class ApprovalRequest(BaseModel):
    buyer: str
    points: int = Field(ge=0, le=1_000_000, strict=True)


class RedeemRequest(BaseModel):
    buyer: str
    store: str
    order_id: str = Field(min_length=1, max_length=80, pattern=r'^\S.*$')
    points: int = Field(gt=0, le=1_000_000, strict=True)


class TransferRequest(BaseModel):
    buyer: str
    recipient: str
    points: int = Field(gt=0, le=1_000_000, strict=True)


class StoreRequest(BaseModel):
    actor: str
    store: str
    enabled: bool


MESSAGES = {
    'Owner only': 'Только администратор может менять список магазинов.',
    'Store disabled': 'Магазин не подключён к программе или отключён.',
    'Purchase already rewarded': 'За эту покупку уже начислены баллы в этом магазине.',
    'Order already redeemed': 'За этот заказ уже выполнено списание.',
    'Purchase too small': 'Для начисления одного балла нужна покупка от 20 рублей.',
    'Invalid purchase amount': 'Сумма покупки должна быть больше нуля и не больше 200 000 рублей.',
    'Supply cap exceeded': 'Достигнут лимит баллов в обращении.',
}


def kopeks(text):
    try:
        value = Decimal(text.replace(',', '.'))
        if not value.is_finite() or value <= 0 or value > 200_000:
            raise ValueError()
        scaled = value * 100
        if scaled != scaled.to_integral_value():
            raise ValueError()
        return int(scaled)
    except (InvalidOperation, ValueError):
        raise ValueError('Укажите сумму от 0,01 до 200 000 рублей, не больше двух знаков после запятой.')


def create_app(chain=None):
    app = FastAPI(title='Partner Loyalty', version='1.0.0')
    app.state.chain = chain or Chain()
    app.mount('/static', StaticFiles(directory=ROOT / 'app/static'), name='static')

    def execute(action):
        try:
            return action()
        except (TransactionFailed, ContractLogicError) as exc:
            message = str(exc)
            logging.getLogger('loyalty').warning('Local EVM rejected transaction: %s', message)
            for source, translation in MESSAGES.items():
                if source in message:
                    raise HTTPException(400, translation)
            raise HTTPException(400, 'EVM отклонила операцию. Проверьте баланс и разрешение на списание; подробности доступны в консоли сервера.') from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.get('/')
    def index():
        return FileResponse(ROOT / 'app/static/index.html')

    @app.get('/api/state')
    def state():
        return app.state.chain.state()

    @app.get('/api/transactions/{tx_hash}')
    def transaction(tx_hash: str):
        try:
            return app.state.chain.transaction(tx_hash)
        except (TransactionNotFound, ValueError):
            raise HTTPException(404, 'Транзакция не найдена в текущей локальной цепочке.')

    @app.post('/api/reward')
    def reward(req: RewardRequest):
        c = app.state.chain
        return execute(lambda: c.send(c.program.functions.reward(c.account(req.customer),
            c.identifier(req.purchase_id.strip()), kopeks(req.rubles)), req.store))

    @app.post('/api/approve')
    def approve(req: ApprovalRequest):
        c = app.state.chain
        return execute(lambda: c.send(c.token.functions.approve(c.program.address, req.points), req.buyer))

    @app.post('/api/redeem')
    def redeem(req: RedeemRequest):
        c = app.state.chain
        return execute(lambda: c.send(c.program.functions.redeem(c.account(req.store),
            c.identifier(req.order_id.strip()), req.points), req.buyer))

    @app.post('/api/transfer')
    def transfer(req: TransferRequest):
        c = app.state.chain
        return execute(lambda: c.send(c.token.functions.transfer(c.account(req.recipient), req.points), req.buyer))

    @app.post('/api/store')
    def store(req: StoreRequest):
        c = app.state.chain
        return execute(lambda: c.send(c.program.functions.setStore(c.account(req.store), req.enabled), req.actor))

    return app


app = create_app()
