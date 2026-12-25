from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from utils.callbacks import RequestCallback, UiCallback
from utils.models import DownloadOption


def _ui_button(text: str, action: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(
        text=text, callback_data=UiCallback(action=action).pack()
    )


def start_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        _ui_button("📖 Help", "help"),
        _ui_button("ℹ️ About", "about"),
    )
    builder.row(_ui_button("✖️ Close", "close"))
    return builder.as_markup()


def help_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        _ui_button("🏠 Home", "home"),
        _ui_button("ℹ️ About", "about"),
    )
    builder.row(_ui_button("✖️ Close", "close"))
    return builder.as_markup()


def about_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        _ui_button("🏠 Home", "home"),
        _ui_button("📖 Help", "help"),
    )
    builder.row(_ui_button("✖️ Close", "close"))
    return builder.as_markup()


def format_keyboard(token: str, options: list[DownloadOption]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for option in options:
        builder.row(
            InlineKeyboardButton(
                text=option.label,
                callback_data=RequestCallback(
                    token=token, action=option.option_id
                ).pack(),
            )
        )
    builder.row(
        InlineKeyboardButton(
            text="✖️ Cancel",
            callback_data=RequestCallback(token=token, action="cancel").pack(),
        )
    )
    return builder.as_markup()
