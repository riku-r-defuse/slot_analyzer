#!/usr/bin/env python3
"""Discord Bot: ハイエナ手入力（V / 1G / 赤7 + 拡張）."""
from __future__ import annotations

import os
import sys
from dataclasses import replace
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from slot_analyzer.discord_notify import DEFAULT_ENV_PATH, _parse_env_file
from slot_analyzer.hyena_manual import ManualInput
from slot_analyzer.hyena_manual_ext import HISTORY_CATEGORY_LABELS
from slot_analyzer.hyena_manual_service import resolve_context, run_manual_check
from slot_analyzer.hyena_manual_revengers import revengers_manual_label
from slot_analyzer.hyena_pending import load_pending_candidate

try:
    import discord
    from discord import app_commands
    from discord.ext import commands
except ImportError:
    print("Install: python -m pip install discord.py", file=sys.stderr)
    raise SystemExit(1)

EXTENDED_HELP = (
    "**②詳細入力（任意）**\n"
    "下のボタンで選んでから **確定** を押してください。\n"
    "・**前々回** = 液晶「前々回当選」の出玉帯\n"
    "・**ガイア** = ガイア抜け後のベル移行\n"
    "・**初当たりG** = 今回AT初当たりから何G経ったか\n"
    "わからなければ **スキップして確定** でOK"
)

REVENGERS_HELP = (
    "**東リベ 現場目視入力**\n"
    "① **打ち出し** → ② **周期pt** → ③ **緑ステ** → ④ **リベンジ** → ⑤ **サブ液晶**\n"
    "わからない項目は **スキップ** でOK。最後に **確定**。"
)


def _load_bot_token() -> str:
    env = _parse_env_file(DEFAULT_ENV_PATH)
    token = env.get("DISCORD_BOT_TOKEN", "").strip() or os.environ.get(
        "DISCORD_BOT_TOKEN", ""
    ).strip()
    if not token:
        raise SystemExit(
            "DISCORD_BOT_TOKEN not set in config/discord.env\n"
            "See config/discord.env.example for setup steps."
        )
    return token


def _default_shop() -> str:
    env = _parse_env_file(DEFAULT_ENV_PATH)
    return env.get("HYENA_DEFAULT_SHOP", "super_dome_shinhorikawa").strip()


def _wari_machine_labels() -> dict[str, str]:
    from slot_analyzer.hyena_wari import MACHINE_LABELS

    return MACHINE_LABELS


def _channel_for_machine(machine_key: str) -> str:
    return "hyena"


async def _finalize_manual(
    interaction: discord.Interaction,
    shop_key: str,
    cd_dai: str,
    manual: ManualInput,
) -> None:
    pending = load_pending_candidate(shop_key, cd_dai)
    machine_key = pending.machine_key if pending else "million_god_kiseki"
    channel = _channel_for_machine(machine_key)
    try:
        hits, message = run_manual_check(
            shop_key,
            cd_dai,
            manual,
            discord_channel=channel,
            notify=True,
        )
    except ValueError as exc:
        await interaction.response.edit_message(content=str(exc), view=None)
        return
    await interaction.response.edit_message(
        content=f"```\n{message}\n```",
        view=None,
    )
    if hits:
        await interaction.followup.send(
            f"台{cd_dai}: 精密候補 **{len(hits)}** 件 → {channel}",
            ephemeral=True,
        )


class HyenaManualView(discord.ui.View):
    def __init__(self, shop_key: str, cd_dai: str, *, needs: list[str]) -> None:
        super().__init__(timeout=300)
        self.shop_key = shop_key
        self.cd_dai = cd_dai
        self.needs = set(needs)
        self.manual = ManualInput()
        self._build_buttons()

    def _step_hint(self) -> str:
        if "v" in self.needs and self.manual.prev_menu_symbol_v is None:
            return "① V → 1G → 赤7（1/3）"
        if "1g" in self.needs and self.manual.chain_1g_announce is None:
            return "① V → 1G → 赤7（2/3）"
        if self.manual.prev_at_trigger_aka7 is None:
            return "① V → 1G → 赤7（3/3）← 次に詳細入力へ"
        return ""

    def _build_buttons(self) -> None:
        if "v" in self.needs and self.manual.prev_menu_symbol_v is None:
            self.add_item(_TriButton("Vあり", True, "v", self))
            self.add_item(_TriButton("Vなし", False, "v", self))
            return
        if "1g" in self.needs and self.manual.chain_1g_announce is None:
            self.add_item(_TriButton("1Gあり", True, "1g", self))
            self.add_item(_TriButton("1Gなし", False, "1g", self))
            return
        if self.manual.prev_at_trigger_aka7 is None:
            self.add_item(_TriButton("赤7あり", True, "aka7", self))
            self.add_item(_TriButton("赤7なし", False, "aka7", self))

    async def apply_choice(
        self,
        interaction: discord.Interaction,
        field: str,
        value: bool,
    ) -> None:
        if field == "v":
            self.manual = replace(self.manual, prev_menu_symbol_v=value)
        elif field == "1g":
            self.manual = replace(self.manual, chain_1g_announce=value)
        else:
            self.manual = replace(self.manual, prev_at_trigger_aka7=value)
        for child in list(self.children):
            self.remove_item(child)
        self._build_buttons()
        if not self.children:
            ext = HyenaExtendedView(self.shop_key, self.cd_dai, self.manual)
            await interaction.response.edit_message(
                content=f"**台{self.cd_dai}**\n{EXTENDED_HELP}",
                view=ext,
            )
            return
        hint = self._step_hint()
        await interaction.response.edit_message(
            content=f"**台{self.cd_dai}** 液晶確認\n{hint}",
            view=self,
        )


class HyenaRevengersView(discord.ui.View):
    """東リベ: 周期pt / リベンジ / サブ液晶."""

    def __init__(self, shop_key: str, cd_dai: str) -> None:
        super().__init__(timeout=300)
        self.shop_key = shop_key
        self.cd_dai = cd_dai
        self.manual = ManualInput()
        self._phase = "exit"
        self._build()

    def _status_line(self) -> str:
        return f"入力=`{revengers_manual_label(self.manual)}`"

    def _build(self) -> None:
        for child in list(self.children):
            self.remove_item(child)
        builders = {
            "exit": self._build_exit,
            "cycle_pt": self._build_cycle_pt,
            "green": self._build_green,
            "revenge": self._build_revenge,
            "sub_lcd": self._build_sub_lcd,
            "confirm": self._build_confirm,
        }
        builders.get(self._phase, self._build_confirm)()

    def _build_exit(self) -> None:
        for label, val in [("AT後", "at"), ("RB後", "rb"), ("リセット", "reset")]:
            self.add_item(_RevPickButton(label, self, "cycle_exit", val, row=0))
        self.add_item(_RevPickButton("スキップ", self, "cycle_exit", "_skip", row=0))
        self.add_item(_RevNavButton("次へ → 周期pt", self, "cycle_pt", row=1))

    def _build_cycle_pt(self) -> None:
        for label, val in [("90pt", "90"), ("150pt", "150"), ("160pt", "160"), ("10pt(緑)", "10")]:
            self.add_item(_RevPickButton(label, self, "cycle_pt", val, row=0))
        self.add_item(_RevPickButton("スキップ", self, "cycle_pt", "_skip", row=0))
        self.add_item(_RevNavButton("← 打ち出し", self, "exit", row=1))
        self.add_item(_RevNavButton("次へ → 緑ステ", self, "green", row=1))

    def _build_green(self) -> None:
        self.add_item(_RevPickButton("緑ステあり", self, "green_stage", "yes", row=0))
        self.add_item(_RevPickButton("緑ステなし", self, "green_stage", "no", row=0))
        self.add_item(_RevPickButton("スキップ", self, "green_stage", "_skip", row=0))
        self.add_item(_RevNavButton("← 周期pt", self, "cycle_pt", row=1))
        self.add_item(_RevNavButton("次へ → リベンジ", self, "revenge", row=1))

    def _build_revenge(self) -> None:
        items = [
            ("駆け抜け", "kakenuke"),
            ("天上天下", "tenjou"),
            ("リベンジCH", "revenge_ch"),
            ("通常", "normal"),
        ]
        for idx, (label, val) in enumerate(items):
            self.add_item(_RevPickButton(label, self, "revenge", val, row=idx // 2))
        self.add_item(_RevPickButton("スキップ", self, "revenge", "_skip", row=2))
        self.add_item(_RevNavButton("← 緑ステ", self, "green", row=3))
        self.add_item(_RevNavButton("次へ → サブ液晶", self, "sub_lcd", row=3))

    def _build_sub_lcd(self) -> None:
        items = [
            ("一虎赤", "itigo_red"),
            ("稀咲紫", "kisaki_purple"),
            ("ドラケン赤", "draken_red"),
            ("武道赤", "budou_red"),
        ]
        for idx, (label, val) in enumerate(items):
            self.add_item(_RevPickButton(label, self, "sub_lcd", val, row=idx // 2))
        self.add_item(_RevPickButton("スキップ", self, "sub_lcd", "_skip", row=2))
        self.add_item(_RevNavButton("← リベンジ", self, "revenge", row=3))
        self.add_item(_RevNavButton("次へ → 確定", self, "confirm", row=3))

    def _build_confirm(self) -> None:
        self.add_item(_RevNavButton("← サブ液晶", self, "sub_lcd", row=0))
        self.add_item(_RevSubmitButton(self, row=0))

    async def apply_pick(
        self,
        interaction: discord.Interaction,
        field: str,
        value: str,
    ) -> None:
        if value == "_skip":
            pass
        elif field == "cycle_exit":
            self.manual = replace(self.manual, cycle_exit=value)
        elif field == "cycle_pt":
            self.manual = replace(self.manual, cycle_pt=int(value))
            if value == "10":
                self.manual = replace(self.manual, green_stage_change=True)
        elif field == "green_stage":
            self.manual = replace(
                self.manual,
                green_stage_change=(value == "yes"),
            )
        elif field == "revenge":
            self.manual = replace(self.manual, revenge_context=value)
        elif field == "sub_lcd":
            self.manual = replace(self.manual, sub_lcd=value)
        await interaction.response.edit_message(
            content=f"**台{self.cd_dai}**\n{REVENGERS_HELP}\n{self._status_line()}",
            view=self,
        )

    async def go_phase(self, interaction: discord.Interaction, phase: str) -> None:
        self._phase = phase
        self._build()
        await interaction.response.edit_message(
            content=f"**台{self.cd_dai}**\n{REVENGERS_HELP}\n{self._status_line()}",
            view=self,
        )


class _RevPickButton(discord.ui.Button):
    def __init__(
        self,
        label: str,
        owner: HyenaRevengersView,
        field: str,
        value: str,
        *,
        row: int,
    ) -> None:
        super().__init__(label=label, style=discord.ButtonStyle.secondary, row=row)
        self.owner = owner
        self.field = field
        self.value = value

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.owner.apply_pick(interaction, self.field, self.value)


class _RevNavButton(discord.ui.Button):
    def __init__(
        self,
        label: str,
        owner: HyenaRevengersView,
        phase: str,
        *,
        row: int,
    ) -> None:
        super().__init__(label=label, style=discord.ButtonStyle.primary, row=row)
        self.owner = owner
        self.phase = phase

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.owner.go_phase(interaction, self.phase)


class _RevSubmitButton(discord.ui.Button):
    def __init__(self, owner: HyenaRevengersView, *, row: int) -> None:
        super().__init__(label="確定", style=discord.ButtonStyle.success, row=row)
        self.owner = owner

    async def callback(self, interaction: discord.Interaction) -> None:
        await _finalize_manual(
            interaction,
            self.owner.shop_key,
            self.owner.cd_dai,
            self.owner.manual,
        )


class HyenaExtendedView(discord.ui.View):
    """前々回 / ガイア / 初当たりG — ボタン中心（スマホ向け）."""

    def __init__(self, shop_key: str, cd_dai: str, manual: ManualInput) -> None:
        super().__init__(timeout=300)
        self.shop_key = shop_key
        self.cd_dai = cd_dai
        self.manual = manual
        self._phase = "prev_prev"
        self._build()

    def _status_line(self) -> str:
        from slot_analyzer.hyena_manual import _category_label, _first_hit_label, _gaea_label

        return (
            f"前々回=`{_category_label(self.manual.prev_prev_category)}` "
            f"/ ガイア=`{_gaea_label(self.manual)}` "
            f"/ 初当たり=`{_first_hit_label(self.manual)}`"
        )

    def _build(self) -> None:
        for child in list(self.children):
            self.remove_item(child)
        if self._phase == "prev_prev":
            self._build_prev_prev()
        elif self._phase == "gaea":
            self._build_gaea()
        elif self._phase == "first_hit":
            self._build_first_hit()
        else:
            self._build_confirm()

    def _build_prev_prev(self) -> None:
        row = 0
        for idx, (key, label) in enumerate(HISTORY_CATEGORY_LABELS.items()):
            if idx == 3:
                row = 1
            short = label if len(label) <= 20 else label[:19] + "…"
            self.add_item(_PickButton(f"前々:{short}", self, "prev_prev", key, row=row))
        self.add_item(_PickButton("前々:スキップ", self, "prev_prev", "_skip", row=2))
        self.add_item(_NavButton("次へ → ガイア", self, "gaea", row=3))

    def _build_gaea(self) -> None:
        items = [
            ("ガイア:なし", "none"),
            ("抜け→1ベル+V", "bell1_V"),
            ("抜け→1ベル+0", "bell1_zero"),
            ("抜け→1ベル+赤7", "bell1_red7"),
            ("抜け→1ベル+GOD", "bell1_GOD"),
            ("抜け→2ベル", "bell2"),
            ("ガイア:スキップ", "_skip"),
        ]
        for idx, (label, value) in enumerate(items):
            self.add_item(_PickButton(label, self, "gaea", value, row=idx // 3))
        self.add_item(_NavButton("← 前々回", self, "prev_prev", row=3))
        self.add_item(_NavButton("次へ → 初当たりG", self, "first_hit", row=3))

    def _build_first_hit(self) -> None:
        self.add_item(_PickButton("初当:37G以内", self, "first_hit", "within", row=0))
        self.add_item(_PickButton("初当:38G以上", self, "first_hit", "over", row=0))
        self.add_item(_PickButton("初当:スキップ", self, "first_hit", "_skip", row=0))
        self.add_item(_NavButton("← ガイア", self, "gaea", row=1))
        self.add_item(_NavButton("次へ → 確定", self, "confirm", row=1))

    def _build_confirm(self) -> None:
        self.add_item(_NavButton("← 初当たりG", self, "first_hit", row=0))
        self.add_item(_SubmitButton(self, row=0))
        self.add_item(_SkipExtendedButton(self, row=1))

    async def apply_pick(
        self,
        interaction: discord.Interaction,
        field: str,
        value: str,
    ) -> None:
        if field == "prev_prev" and value != "_skip":
            self.manual = replace(self.manual, prev_prev_category=value)
        elif field == "gaea":
            self.manual = _apply_gaea(self.manual, value)
        elif field == "first_hit":
            if value == "within":
                self.manual = replace(self.manual, first_hit_within_37=True)
            elif value == "over":
                self.manual = replace(self.manual, first_hit_within_37=False)
        await interaction.response.edit_message(
            content=f"**台{self.cd_dai}**\n{EXTENDED_HELP}\n{self._status_line()}",
            view=self,
        )

    async def go_phase(self, interaction: discord.Interaction, phase: str) -> None:
        self._phase = phase
        self._build()
        await interaction.response.edit_message(
            content=f"**台{self.cd_dai}**\n{EXTENDED_HELP}\n{self._status_line()}",
            view=self,
        )


def _apply_gaea(manual: ManualInput, value: str) -> ManualInput:
    if value in {"_skip", ""}:
        return manual
    if value == "none":
        return replace(
            manual,
            after_gaea_stage_exit=False,
            gaea_bell_count=None,
            gaea_prev_symbol=None,
        )
    if value == "bell2":
        return replace(
            manual,
            after_gaea_stage_exit=True,
            gaea_bell_count=2,
            gaea_prev_symbol=None,
        )
    if value.startswith("bell1_"):
        sym_map = {
            "bell1_V": "V",
            "bell1_zero": "zero",
            "bell1_red7": "red7",
            "bell1_GOD": "GOD",
            "bell1_other": None,
        }
        return replace(
            manual,
            after_gaea_stage_exit=True,
            gaea_bell_count=1,
            gaea_prev_symbol=sym_map.get(value),
        )
    return manual


class _TriButton(discord.ui.Button):
    def __init__(
        self,
        label: str,
        value: bool,
        field: str,
        owner: HyenaManualView,
    ) -> None:
        super().__init__(label=label, style=discord.ButtonStyle.primary)
        self.value = value
        self.field = field
        self.owner = owner

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.owner.apply_choice(interaction, self.field, self.value)


class _PickButton(discord.ui.Button):
    def __init__(
        self,
        label: str,
        owner: HyenaExtendedView,
        field: str,
        value: str,
        *,
        row: int,
    ) -> None:
        super().__init__(
            label=label,
            style=discord.ButtonStyle.secondary,
            row=row,
        )
        self.owner = owner
        self.field = field
        self.value = value

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.owner.apply_pick(interaction, self.field, self.value)


class _NavButton(discord.ui.Button):
    def __init__(
        self,
        label: str,
        owner: HyenaExtendedView,
        phase: str,
        *,
        row: int,
    ) -> None:
        super().__init__(
            label=label,
            style=discord.ButtonStyle.primary,
            row=row,
        )
        self.owner = owner
        self.phase = phase

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.owner.go_phase(interaction, self.phase)


class _SubmitButton(discord.ui.Button):
    def __init__(self, owner: HyenaExtendedView, *, row: int) -> None:
        super().__init__(
            label="確定",
            style=discord.ButtonStyle.success,
            row=row,
        )
        self.owner = owner

    async def callback(self, interaction: discord.Interaction) -> None:
        await _finalize_manual(
            interaction,
            self.owner.shop_key,
            self.owner.cd_dai,
            self.owner.manual,
        )


class _SkipExtendedButton(discord.ui.Button):
    def __init__(self, owner: HyenaExtendedView, *, row: int) -> None:
        super().__init__(
            label="スキップして確定",
            style=discord.ButtonStyle.secondary,
            row=row,
        )
        self.owner = owner

    async def callback(self, interaction: discord.Interaction) -> None:
        await _finalize_manual(
            interaction,
            self.owner.shop_key,
            self.owner.cd_dai,
            self.owner.manual,
        )


async def _start_hyena_check(
    interaction: discord.Interaction,
    cd_dai: str,
    shop_key: str,
) -> None:
    cd_dai = cd_dai.strip().zfill(4) if cd_dai.isdigit() else cd_dai.strip()
    pending = load_pending_candidate(shop_key, cd_dai)
    machine_key = pending.machine_key if pending else None
    if machine_key is None:
        resolved = resolve_context(shop_key, cd_dai)
        if resolved is not None:
            machine_key = resolved[1]

    if machine_key == "tokyo_revengers":
        ctx_line = ""
        if pending:
            ctx_line = (
                f"最終G={pending.final_game} / 差枚~{pending.diff_coins}\n"
            )
        view = HyenaRevengersView(shop_key, cd_dai)
        await interaction.response.send_message(
            f"**台{cd_dai}** 東リベ現場目視\n{REVENGERS_HELP}\n{ctx_line}",
            view=view,
            ephemeral=True,
        )
        return

    intro = (
        f"**台{cd_dai}** 液晶確認\n"
        "**① V → 1G → 赤7** を順に押す\n"
        "→ **② 前々回 / ガイア / 初当たりG**（任意）\n"
        "① V → 1G → 赤7（1/3）"
    )
    if pending is None:
        await interaction.response.send_message(
            f"{intro}\n\n台{cd_dai} は本日の候補未登録。SQLite データがあれば判定します。",
            view=HyenaManualView(shop_key, cd_dai, needs=["v", "1g", "aka7"]),
            ephemeral=True,
        )
        return
    ctx_line = (
        f"最終G={pending.final_game} / 出玉~{pending.prev_at_payout_proxy}\n"
    )
    pending_needs = list(dict.fromkeys([*pending.needs_check, "aka7"]))
    view = HyenaManualView(shop_key, cd_dai, needs=pending_needs)
    await interaction.response.send_message(
        f"{intro}\n{ctx_line}",
        view=view,
        ephemeral=True,
    )


class HyenaBot(commands.Bot):
    def __init__(self) -> None:
        intents = discord.Intents.default()
        super().__init__(command_prefix="!", intents=intents)
        self.default_shop = _default_shop()

    async def setup_hook(self) -> None:
        shop_default = self.default_shop

        @self.tree.command(
            name="hyena",
            description="ハイエナ手入力（ゴッド: V/1G/赤7、東リベ: 周期pt/リベンジ）",
        )
        @app_commands.describe(cd_dai="台番（例: 685）", shop="店舗キー（省略可）")
        async def hyena_cmd(
            interaction: discord.Interaction,
            cd_dai: str,
            shop: str | None = None,
        ) -> None:
            await _start_hyena_check(interaction, cd_dai, shop or shop_default)

        @self.tree.command(
            name="wari",
            description="機械割チェック（データ非公開店OK・台の状況を入力）",
        )
        @app_commands.describe(
            machine="機種",
            g="現在G（通常時の経過G数）",
            diff="差枚（マイナスは-付き、任意）",
            through="スルー回数（REG/CZ、任意）",
            prev_payout="前回出玉（任意）",
            prev_g="前回当選G（任意）",
        )
        @app_commands.choices(
            machine=[
                app_commands.Choice(name=label, value=key)
                for key, label in _wari_machine_labels().items()
            ]
        )
        async def wari_cmd(
            interaction: discord.Interaction,
            machine: app_commands.Choice[str],
            g: int | None = None,
            diff: int | None = None,
            through: int | None = None,
            prev_payout: int | None = None,
            prev_g: int | None = None,
        ) -> None:
            from slot_analyzer.hyena_wari import format_wari_message

            message = format_wari_message(
                machine.value,
                final_game=g,
                diff_coins=diff,
                reg_through=through,
                prev_payout=prev_payout,
                prev_g=prev_g,
            )
            await interaction.response.send_message(message, ephemeral=True)

        @self.tree.command(
            name="now",
            description="今座れそうな厚い台（最新の監視結果を即返す）",
        )
        @app_commands.describe(shop="店舗キー（省略可）")
        async def now_cmd(
            interaction: discord.Interaction,
            shop: str | None = None,
        ) -> None:
            from slot_analyzer.config import load_config
            from slot_analyzer.hyena_now_board import (
                format_now_board_message,
                load_now_board,
            )

            key = (shop or shop_default).strip()
            cfg_shop = load_config().shops.get(key)
            shop_name = cfg_shop.name if cfg_shop else key
            board = load_now_board(key)
            message = format_now_board_message(shop_name, board)
            await interaction.response.send_message(message, ephemeral=True)

        await self.tree.sync()

    async def on_ready(self) -> None:
        print(f"hyena bot ready: {self.user}", flush=True)


def main() -> int:
    token = _load_bot_token()
    bot = HyenaBot()
    bot.run(token)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
