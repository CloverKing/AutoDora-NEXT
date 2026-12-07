#!/usr/bin/env python3
"""
Build ToS Domain High-Frequency Character Vocabulary (`assets/ocr/tos_domain_chars.txt`)
========================================================================================
Extracts every authentic Traditional/Simplified Chinese, English, digit, and skill-symbol
character appearing across:
  - `android/app/src/main/assets/tos_authoritative_skills_499.json`
  - `android/app/src/main/assets/tos_stage_wiki_bundle_140.json`
  - `android/app/src/main/assets/tos_enemy_skill_rules_v2.json`
  - Essential ToS Stage Info / Popup UI vocabulary (both zh-TW and zh-CN)

Used by `PaddleOcrPostprocess.ctcGreedyDecode(..., domainPriorMask=...)` to softly
suppress alien scripts (e.g. Japanese Shinjitai `撃/変/転/気` vs authentic `擊/變/轉/氣`)
without ever hard-blocking novel collaboration character names.
"""

from __future__ import annotations

from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
ASSETS_DIR = REPO_ROOT / "android" / "app" / "src" / "main" / "assets"
OUT_PATH = ASSETS_DIR / "ocr" / "tos_domain_chars.txt"

EXTRA_TOS_UI_TEXT = (
    # Traditional & Simplified ToS UI / Stage Info / Battle Popup essentials
    "關卡資訊关卡资讯敵人技能敌人技能隊伍資訊队伍资讯基本資訊基本资讯"
    "生命力攻擊力攻击力防禦力防御力回合階段阶段目前當前当前進行中进行中"
    "點擊空白處關閉点击空白处关闭離開戰鬥离开战斗關閉关闭取消確認确认確定确定"
    "水火木光暗心神魔人類兽獸龍龙妖精機械机械強化强化弱化鎖定锁定"
    "風化风化電擊电击冰凍冰冻冰封化血石化爆彈炸彈炸弹問號问号隱藏隐藏"
    "黑白幽閉幽闭灼熱灼热燃燒燃烧煉獄炼狱邪能荊棘荆棘凝結凝结泡沫"
    "流光魔力刺血加護加护音樂音符拼圖拼图暴風暴风碎裂黑洞血浴結界结界"
    "起結有序起结有序連環光牢连环光牢始終盾始终盾首消疊珠叠珠直行橫行横行"
    "十字盾康寶連擊连击追擊追击反擊反击無效无效無視无视豁免免疫中毒"
    "點燃点燃腐蝕腐蚀軌跡轨迹轉換转换掉落天降引爆移除消除保留至少最多"
    "剛好刚好指定屬性属性種族种族隊長队长戰友战友成員成员主動技主动技"
    "隊伍技队伍技龍刻龙刻界限突破擴版扩版違建违建初級初级中級中级高級高级"
    "超級超级地獄級地狱级夢魘級梦魇级災厄級灾厄级王者輪迴轮回遺跡遗迹"
    "虛影世界虚影世界古神遺跡古神遗迹旅人的記憶旅人的记忆雙週双周討伐戰讨伐战"
    "修羅場修罗场公會任務公会任务競技場竞技场召喚師召唤师體力体力經驗值经验值"
    "WAVEBOSSHPATKDEFCDLV%"
    "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
    "【】（）()「」『』《》〈〉、。，,．.：:；;！!？?＋+－-×÷＝=≥≤＞>＜<／/・•⇒→←↑↓%％~～"
)


def build_domain_vocab() -> list[str]:
    chars: set[str] = set()
    sources = [
        ASSETS_DIR / "tos_authoritative_skills_499.json",
        ASSETS_DIR / "tos_stage_wiki_bundle_140.json",
        ASSETS_DIR / "tos_enemy_skill_rules_v2.json",
    ]
    for src in sources:
        if not src.is_file():
            continue
        text = src.read_text(encoding="utf-8")
        for ch in text:
            if _is_valid_domain_char(ch):
                chars.add(ch)

    for ch in EXTRA_TOS_UI_TEXT:
        if _is_valid_domain_char(ch):
            chars.add(ch)

    # Intersect with actual PP-OCRv5 dictionary so every entry maps cleanly to a real token
    dict_path = ASSETS_DIR / "ocr" / "ppocrv5_dict.txt"
    if dict_path.is_file():
        pp_vocab = set(dict_path.read_text(encoding="utf-8").splitlines())
        chars = chars & pp_vocab

    ordered = sorted(chars)
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text("\n".join(ordered) + "\n", encoding="utf-8")
    return ordered


def _is_valid_domain_char(ch: str) -> bool:
    if not ch or ch.isspace():
        return False
    cp = ord(ch)
    if ch in ('"', "\\", "{", "}", "[", "]") and ch not in "【】()（）":
        return False
    return (
        (0x4E00 <= cp <= 0x9FFF)
        or (0x3400 <= cp <= 0x4DBF)
        or (0x3000 <= cp <= 0x303F)
        or (0xFF00 <= cp <= 0xFFEF)
        or (0x21 <= cp <= 0x7E)
        or ch in "≥≤×÷・•⇒→←↑↓★☆●○◆◇■□▲△▼▽"
    )


if __name__ == "__main__":
    out = build_domain_vocab()
    print(f"[OK] Wrote {len(out)} ToS domain OCR chars -> {OUT_PATH.relative_to(REPO_ROOT)}")
