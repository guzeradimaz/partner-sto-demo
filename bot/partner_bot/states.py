from aiogram.fsm.state import State, StatesGroup


class BookFlow(StatesGroup):
    car = State()
    phone = State()


class BodyFlow(StatesGroup):
    car = State()
    photo = State()


class AdminFlow(StatesGroup):
    review = State()
    photo_price = State()
    manual_client = State()
