package com.autodora.next.ui

import android.content.Context
import android.content.res.Configuration
import android.os.LocaleList
import com.autodora.next.R
import com.autodora.next.data.AppLanguage
import com.autodora.next.data.ThemeMode
import com.autodora.next.model.ElementPriority
import com.autodora.next.model.MatchTiming
import com.autodora.next.model.Pad0BlindBoardMode
import com.autodora.next.model.Pad0DamageStyle
import com.autodora.next.model.PadClassicDamageStyle
import com.autodora.next.model.RaceType
import com.autodora.next.model.RuleConfig
import com.autodora.next.model.ShieldVerdict
import com.autodora.next.model.ShieldVerdictStatus
import com.autodora.next.model.StrategyGoalMode
import com.autodora.next.model.TargetShape
import com.autodora.next.model.TeamBasePreset
import com.autodora.next.model.WaveShieldChip
import com.autodora.next.touch.ActiveTouchBackend
import com.autodora.next.touch.Pad0TouchMode
import com.autodora.next.touch.SwipeSpeedPreset
import com.autodora.next.touch.TouchEngineMode
import com.autodora.next.touch.shizuku.ShizukuStatus
import com.autodora.next.vision.BoardAutoPolicyItem
import java.util.Locale

/**
 * Live zero-restart locale switcher backed by Android XML string resources
 * (`values/strings.xml`, `values-zh-rTW/strings.xml`, `values-en/strings.xml`).
 * Works identically for both Jetpack Compose Activity and OverlayControllerService!
 */
object LocaleHelper {

    fun localizedContext(base: Context, language: AppLanguage): Context {
        val locale = when (language) {
            AppLanguage.SYSTEM -> return base
            AppLanguage.ZH_CN -> Locale.SIMPLIFIED_CHINESE
            AppLanguage.ZH_TW -> Locale.TRADITIONAL_CHINESE
            AppLanguage.EN -> Locale.ENGLISH
        }
        val cfg = Configuration(base.resources.configuration)
        cfg.setLocales(LocaleList(locale))
        return base.createConfigurationContext(cfg)
    }

    fun elementLabel(ctx: Context, elemIndex: Int): String = when (elemIndex) {
        0 -> ctx.getString(R.string.elem_water)
        1 -> ctx.getString(R.string.elem_fire)
        2 -> ctx.getString(R.string.elem_wood)
        3 -> ctx.getString(R.string.elem_light)
        4 -> ctx.getString(R.string.elem_dark)
        5 -> ctx.getString(R.string.elem_heart)
        6 -> ctx.getString(R.string.pad0_orb_jammer)
        7 -> ctx.getString(R.string.pad0_orb_poison)
        8 -> ctx.getString(R.string.pad0_orb_mortal_poison)
        9 -> ctx.getString(R.string.pad0_orb_bomb)
        else -> "?"
    }

    fun raceShortLabel(ctx: Context, race: RaceType): String = when (race) {
        RaceType.GOD -> ctx.getString(R.string.race_short_god)
        RaceType.DEMON -> ctx.getString(R.string.race_short_demon)
        RaceType.HUMAN -> ctx.getString(R.string.race_short_human)
        RaceType.BEAST -> ctx.getString(R.string.race_short_beast)
        RaceType.DRAGON -> ctx.getString(R.string.race_short_dragon)
        RaceType.ELF -> ctx.getString(R.string.race_short_elf)
        RaceType.MACHINA -> ctx.getString(R.string.race_short_machina)
        RaceType.NONE -> ctx.getString(R.string.race_any)
    }

    fun themeLabel(ctx: Context, mode: ThemeMode): String = when (mode) {
        ThemeMode.SYSTEM -> ctx.getString(R.string.theme_system)
        ThemeMode.LIGHT -> ctx.getString(R.string.theme_light)
        ThemeMode.DARK -> ctx.getString(R.string.theme_dark)
    }

    fun languageLabel(ctx: Context, lang: AppLanguage): String = when (lang) {
        AppLanguage.SYSTEM -> ctx.getString(R.string.lang_system)
        AppLanguage.ZH_CN -> ctx.getString(R.string.lang_zh_cn)
        AppLanguage.ZH_TW -> ctx.getString(R.string.lang_zh_tw)
        AppLanguage.EN -> ctx.getString(R.string.lang_en)
    }

    fun speedLabel(ctx: Context, preset: SwipeSpeedPreset): String = when (preset) {
        SwipeSpeedPreset.TURBO_2S -> ctx.getString(R.string.speed_turbo)
        SwipeSpeedPreset.FAST_3S -> ctx.getString(R.string.speed_fast)
        SwipeSpeedPreset.BRISK_4S -> ctx.getString(R.string.speed_brisk)
        SwipeSpeedPreset.STANDARD -> ctx.getString(R.string.speed_standard)
        SwipeSpeedPreset.SMOOTH_6S -> ctx.getString(R.string.speed_smooth)
        SwipeSpeedPreset.STEADY -> ctx.getString(R.string.speed_steady)
    }

    fun pad0TouchModeLabel(ctx: Context, mode: Pad0TouchMode): String = when (mode) {
        Pad0TouchMode.CHAINED_SMOOTH -> ctx.getString(R.string.pad0_touch_chained)
        Pad0TouchMode.SINGLE_ATOMIC_SMOOTH -> ctx.getString(R.string.pad0_touch_atomic)
        Pad0TouchMode.DIRECT_NO_PRIME -> ctx.getString(R.string.pad0_touch_direct)
    }

    fun pad0DamageStyleLabel(ctx: Context, style: Pad0DamageStyle): String = when (style) {
        Pad0DamageStyle.COMBO_FIRST -> ctx.getString(R.string.pad0_style_combo_first)
        Pad0DamageStyle.TPA_4_COMBO -> ctx.getString(R.string.pad0_style_tpa4)
        Pad0DamageStyle.MASS_5_COMBO -> ctx.getString(R.string.pad0_style_mass5)
        Pad0DamageStyle.CONNECT_6_COMBO -> ctx.getString(R.string.pad0_style_connect6)
        Pad0DamageStyle.CONNECT_8_COMBO -> ctx.getString(R.string.pad0_style_connect8)
    }

    fun padClassicDamageStyleLabel(ctx: Context, style: PadClassicDamageStyle): String = when (style) {
        PadClassicDamageStyle.COMBO_FIRST -> ctx.getString(R.string.pad0_style_combo_first)
        PadClassicDamageStyle.TPA_4_COMBO -> ctx.getString(R.string.pad_classic_style_tpa4)
        PadClassicDamageStyle.ROW_6_COMBO -> ctx.getString(R.string.pad_classic_style_row6)
        PadClassicDamageStyle.CONNECT_12_COMBO -> ctx.getString(R.string.pad_classic_style_connect12)
        PadClassicDamageStyle.VDP_3X3_COMBO -> ctx.getString(R.string.pad_classic_style_vdp3x3)
        PadClassicDamageStyle.T_SHAPE_5_COMBO -> ctx.getString(R.string.pad_classic_style_t5)
        PadClassicDamageStyle.L_SHAPE_5_COMBO -> ctx.getString(R.string.pad_classic_style_l5)
    }

    fun pad0BlindBoardModeLabel(ctx: Context, mode: Pad0BlindBoardMode): String = when (mode) {
        Pad0BlindBoardMode.OFF -> ctx.getString(R.string.pad0_blind_off)
        Pad0BlindBoardMode.AUTO_SWEEP_AND_SOLVE -> ctx.getString(R.string.pad0_blind_auto_sweep_solve)
        Pad0BlindBoardMode.AUTO_SWEEP_ONLY -> ctx.getString(R.string.pad0_blind_auto_sweep_only)
        Pad0BlindBoardMode.FORCE_SWEEP_AND_SOLVE -> ctx.getString(R.string.pad0_blind_force_sweep_solve)
    }

    fun touchEngineModeLabel(ctx: Context, mode: TouchEngineMode): String = when (mode) {
        TouchEngineMode.AUTO_PREFER_SHIZUKU -> ctx.getString(R.string.touch_engine_auto)
        TouchEngineMode.ACCESSIBILITY -> ctx.getString(R.string.touch_engine_a11y)
        TouchEngineMode.SHIZUKU -> ctx.getString(R.string.touch_engine_shizuku)
    }

    fun activeTouchBackendLabel(
        ctx: Context,
        backend: ActiveTouchBackend,
        shizukuStatus: ShizukuStatus
    ): String = when (backend) {
        ActiveTouchBackend.SHIZUKU -> {
            val info = shizukuStatus.deviceSummary.ifBlank { "deviceId=${shizukuStatus.touchDeviceId}" }
            ctx.getString(R.string.touch_engine_active_shizuku_fmt, info)
        }
        ActiveTouchBackend.ACCESSIBILITY -> ctx.getString(R.string.touch_engine_active_a11y)
        ActiveTouchBackend.NONE -> ctx.getString(R.string.touch_engine_active_none)
    }

    fun goalModeLabel(ctx: Context, mode: StrategyGoalMode): String = when (mode) {
        StrategyGoalMode.HIGH_COMBO -> ctx.getString(R.string.goal_group_high_combo)
        StrategyGoalMode.N_COLOR_BALANCE -> ctx.getString(R.string.goal_group_n_balance)
        StrategyGoalMode.N_COLOR_ALL -> ctx.getString(R.string.goal_group_n_all)
        StrategyGoalMode.SINGLE_COLOR_X_ORBS -> ctx.getString(R.string.goal_group_single_x)
        StrategyGoalMode.MULTI_COLOR_X_ORBS -> ctx.getString(R.string.goal_group_multi_x)
        StrategyGoalMode.THREE_COLORS -> ctx.getString(R.string.goal_3_colors)
        StrategyGoalMode.FOUR_COLORS -> ctx.getString(R.string.goal_4_colors)
        StrategyGoalMode.FIVE_COLORS -> ctx.getString(R.string.goal_5_colors)
        StrategyGoalMode.FIVE_ORBS_SINGLE -> ctx.getString(R.string.goal_5_single)
        StrategyGoalMode.FIVE_ORBS_MULTI -> ctx.getString(R.string.goal_5_multi)
        StrategyGoalMode.SIX_ORBS -> ctx.getString(R.string.goal_6_orbs)
        StrategyGoalMode.SEVEN_ORBS -> ctx.getString(R.string.goal_7_orbs)
        StrategyGoalMode.EIGHT_ORBS -> ctx.getString(R.string.goal_8_orbs)
        StrategyGoalMode.NINE_ORBS -> ctx.getString(R.string.goal_9_orbs)
    }

    fun goalSummary(ctx: Context, cfg: RuleConfig): String {
        val g = cfg.goalMode.normalizedGroup()
        val n = if (cfg.goalMode == g) cfg.goalParamN else cfg.goalMode.defaultParamN()
        val x = if (cfg.goalMode == g) cfg.goalParamX else cfg.goalMode.defaultParamX()
        return when (g) {
            StrategyGoalMode.HIGH_COMBO -> ctx.getString(R.string.goal_group_high_combo)
            StrategyGoalMode.N_COLOR_BALANCE -> ctx.getString(R.string.goal_summary_n_balance, n.coerceIn(2, 5))
            StrategyGoalMode.N_COLOR_ALL -> ctx.getString(R.string.goal_summary_n_all, n.coerceIn(2, 6))
            StrategyGoalMode.SINGLE_COLOR_X_ORBS -> {
                val base = ctx.getString(R.string.goal_summary_single_x, x.coerceIn(4, 9))
                if (cfg.goalTargetElement in 0..5) "$base·${elementLabel(ctx, cfg.goalTargetElement)}" else base
            }
            StrategyGoalMode.MULTI_COLOR_X_ORBS -> ctx.getString(R.string.goal_summary_multi_x, n.coerceIn(2, 5), x.coerceIn(4, 9))
            else -> goalModeLabel(ctx, cfg.goalMode)
        }
    }

    /**
     * Dynamically formats any active [WaveShieldChip] into the CURRENT UI language so switching
     * languages or importing auto-detected shields never leaves mismatched-language pill labels.
     */
    fun formatWaveChipLabel(ctx: Context, chip: WaveShieldChip): String {
        val elemNames = (0..5).filter { (chip.paramElementMask and (1 shl it)) != 0 }
            .joinToString("") { elementLabel(ctx, it) }
        return when (chip.id) {
            "min_combo" -> "${ctx.getString(R.string.combo_type_min_total)} ≥${chip.paramInt}"
            "max_combo" -> "${ctx.getString(R.string.combo_type_max_total)} ≤${chip.paramInt}"
            "min_first_combo" -> "${ctx.getString(R.string.combo_type_min_first)} ≥${chip.paramInt}"
            "min_first_elem_combo" -> "${ctx.getString(R.string.combo_type_min_first_elem)} ≥${chip.paramInt}"
            "exact_combo" -> "${ctx.getString(R.string.combo_type_exact_total)} ${chip.paramInt}"
            "exact_first_combo" -> "${ctx.getString(R.string.combo_type_exact_first)} ${chip.paramInt}"
            "wave1_same_kind" -> "${ctx.getString(R.string.combo_type_wave1_same_kind)} ${chip.paramInt}"
            "wave1_distinct_kind" -> "${ctx.getString(R.string.combo_type_wave1_distinct_kind)} ${chip.paramInt}"
            "zero_combo" -> ctx.getString(R.string.combo_type_zero)
            "no_cascade" -> ctx.getString(R.string.shield_no_cascade)
            "odd_combo" -> {
                val scope = ctx.getString(if (chip.paramInt == 1) R.string.combo_parity_scope_total else R.string.combo_parity_scope_first)
                "${ctx.getString(R.string.combo_type_odd)}（$scope）"
            }
            "even_combo" -> {
                val scope = ctx.getString(if (chip.paramInt == 1) R.string.combo_parity_scope_total else R.string.combo_parity_scope_first)
                "${ctx.getString(R.string.combo_type_even)}（$scope）"
            }
            "same_combo_elements" -> ctx.getString(R.string.combo_extra_same_c)
            "second_wave_combo" -> {
                val isExact = (chip.paramInt and 0x100) != 0
                val n = (chip.paramInt and 0xFF).coerceAtLeast(1)
                ctx.getString(if (isExact) R.string.combo_second_wave_exact_fmt else R.string.combo_extra_second_wave, n)
            }
            "same_elem_combos" -> {
                val n = chip.paramInt.coerceAtLeast(2)
                val base = ctx.getString(R.string.combo_extra_same_elem, n)
                if (elemNames.isNotEmpty()) "$base·$elemNames" else base
            }
            "equal_pair_light_dark" -> {
                if ((chip.paramElementMask and 0x100) != 0) {
                    val m = chip.paramElementMask and 0x3F
                    val joined = (0..5).filter { (m and (1 shl it)) != 0 }.joinToString("=") { elementLabel(ctx, it) }
                    ctx.getString(R.string.combo_extra_equal_multi_fmt, joined.ifEmpty { "${elementLabel(ctx, 3)}=${elementLabel(ctx, 4)}" })
                } else {
                    val a = if (chip.paramElementMask != 0) (chip.paramElementMask and 0x0F).coerceIn(0, 5) else 3
                    val b = if (chip.paramElementMask != 0) ((chip.paramElementMask ushr 4) and 0x0F).coerceIn(0, 5) else 4
                    ctx.getString(R.string.combo_extra_equal_pair, elementLabel(ctx, a), elementLabel(ctx, b))
                }
            }
            "min_distinct_elements" -> ctx.getString(R.string.elem_min_distinct_fmt, chip.paramInt.coerceIn(2, 6))
            "require_elements" -> {
                val reqMask = chip.paramElementMask and 0x3F
                val perColorEnch = (chip.paramElementMask ushr 8) and 0x3F
                val effEnch = if (perColorEnch != 0) perColorEnch else if (chip.paramInt == 1) reqMask else 0
                val formatted = (0..5).filter { (reqMask and (1 shl it)) != 0 }.joinToString("") { idx ->
                    val name = elementLabel(ctx, idx)
                    if ((effEnch and (1 shl idx)) != 0) "$name+" else name
                }
                formatted.ifEmpty { chip.label }
            }
            "elem_burst_shield" -> {
                val targetOrbs = chip.paramInt.coerceIn(3, 30)
                val targetElems = elemNames.ifEmpty { elementLabel(ctx, 1) }
                ctx.getString(R.string.elem_burst_fmt, targetElems, targetOrbs)
            }
            "max_element_orbs" -> {
                val maxOrbs = chip.paramInt.coerceIn(0, 30)
                val targetElems = elemNames.ifEmpty { elementLabel(ctx, 1) }
                ctx.getString(R.string.elem_max_orbs_fmt, targetElems, maxOrbs)
            }
            "five_elements" -> (0..4).joinToString("") { elementLabel(ctx, it) }
            "five_elements_enchanted" -> (0..4).joinToString("") { elementLabel(ctx, it) } + "·" + ctx.getString(R.string.ov_puzzle_ench)
            "three_elements" -> (0..2).joinToString("") { elementLabel(ctx, it) }
            "anti_first_wave" -> if (elemNames.isNotEmpty()) "${ctx.getString(R.string.elem_limit_anti)}:$elemNames" else ctx.getString(R.string.elem_limit_anti)
            "forbid_all" -> if (elemNames.isNotEmpty()) "${ctx.getString(R.string.elem_limit_forbid)}:$elemNames" else ctx.getString(R.string.elem_limit_forbid)
            "clear_all_element" -> if (elemNames.isNotEmpty()) "${ctx.getString(R.string.elem_limit_clear_all)}:$elemNames" else ctx.getString(R.string.elem_limit_clear_all)
            "keep_element_at_least_one" -> if (elemNames.isNotEmpty()) "${ctx.getString(R.string.elem_limit_keep_one)}:$elemNames" else ctx.getString(R.string.elem_limit_keep_one)
            "unmatchable_elements" -> if (elemNames.isNotEmpty()) "${ctx.getString(R.string.elem_limit_unmatchable)}:$elemNames" else ctx.getString(R.string.elem_limit_unmatchable)
            "digital_orb_count" -> ctx.getString(R.string.shield_digital_orbs_fmt, chip.paramInt.coerceIn(1, 48))
            "first_wave_full_clear" -> ctx.getString(R.string.shield_full_clear)
            "any_enchanted_orb_shield" -> ctx.getString(R.string.shield_any_enchanted_orb)
            "race_orb_shield" -> {
                val raceMask = chip.paramInt and 0x7F
                val base = ctx.getString(R.string.shield_race_orb)
                if (raceMask != 0) {
                    val races = RaceType.ALL_RACES
                        .filter { (raceMask and it.bitMask) != 0 }
                        .joinToString("") { raceShortLabel(ctx, it) }
                    "$base:$races"
                } else {
                    base
                }
            }
            "forbid_race_orb_shield" -> {
                val raceMask = chip.paramInt and 0x7F
                val base = ctx.getString(R.string.shield_forbid_race_orb)
                if (raceMask != 0) {
                    val races = RaceType.ALL_RACES
                        .filter { (raceMask and it.bitMask) != 0 }
                        .joinToString("") { raceShortLabel(ctx, it) }
                    "$base:$races"
                } else {
                    base
                }
            }
            "start_element_shield" -> {
                val target = elemNames.ifEmpty { elementLabel(ctx, 0) }
                ctx.getString(R.string.start_element_fmt, target)
            }
            "exact_elem_orbs_shield" -> {
                val target = elemNames.ifEmpty { "${elementLabel(ctx, 0)}${elementLabel(ctx, 1)}" }
                ctx.getString(R.string.exact_elem_orbs_fmt, target, chip.paramInt.coerceIn(3, 15))
            }
            "temp_balance_shield" -> {
                val upEl = if (chip.paramElementMask != 0) (chip.paramElementMask and 0x0F).coerceIn(0, 5) else 1
                val downEl = if (chip.paramElementMask != 0) ((chip.paramElementMask ushr 4) and 0x0F).coerceIn(0, 5) else 0
                val delta = chip.paramInt.coerceIn(-15, 15)
                val deltaStr = if (delta >= 0) "+$delta" else "$delta"
                ctx.getString(R.string.temp_balance_fmt, elementLabel(ctx, upEl), elementLabel(ctx, downEl), deltaStr)
            }
            "char_orb_first_wave" -> ctx.getString(R.string.shield_char_orb_first)
            "starting_buoy_shield" -> ctx.getString(R.string.shield_starting_buoy)
            "forbid_weakened_orb" -> ctx.getString(R.string.shield_forbid_weakened)
            "luminous_orb_shield" -> ctx.getString(R.string.shield_luminous_orb)
            "puzzle_shield" -> {
                val strict = (chip.paramInt and 1) != 0
                val ench = (chip.paramInt and 2) != 0
                val elemEnc = (chip.paramInt ushr 2) and 0x0F
                val shapeId = (chip.paramInt ushr 8) and 0x0F
                val raceMask = chip.paramElementMask and 0x7F
                val anyRace = (chip.paramElementMask and 0x80) != 0
                val parts = buildList {
                    add(ctx.getString(if (strict) R.string.puzzle_mode_strict else R.string.puzzle_mode_normal))
                    if (ench) add(ctx.getString(R.string.ov_puzzle_ench))
                    if (elemEnc in 1..6) add(elementLabel(ctx, elemEnc - 1))
                    if (raceMask != 0) {
                        add(RaceType.ALL_RACES.filter { (raceMask and it.bitMask) != 0 }.joinToString("") { raceShortLabel(ctx, it) })
                    } else if (anyRace) {
                        add(ctx.getString(R.string.matrix_cond_req_race))
                    }
                    if (shapeId > 0) add(puzzleShapeLabel(ctx, shapeId))
                }
                parts.joinToString("·")
            }
            "strict_puzzle" -> ctx.getString(R.string.puzzle_mode_strict)
            "loose_puzzle" -> ctx.getString(R.string.puzzle_mode_normal)
            "enchanted_puzzle" -> "${ctx.getString(R.string.puzzle_mode_strict)}·${ctx.getString(R.string.ov_puzzle_ench)}"
            "cross_shield", "cross_shield_2", "cross_shield_3" -> {
                val cnt = (chip.paramInt and 0x0F).coerceIn(1, 3)
                val distinct = (chip.paramInt and 0x20) != 0
                val base = when (cnt) {
                    1 -> ctx.getString(R.string.cross_1)
                    2 -> ctx.getString(R.string.cross_2)
                    else -> ctx.getString(R.string.cross_3)
                }
                when {
                    elemNames.isNotEmpty() -> "$base·$elemNames"
                    distinct -> "$base(≠)"
                    else -> base
                }
            }
            "l_shape" -> {
                val cnt = (if (chip.paramInt > 0) chip.paramInt else 1).coerceIn(1, 3)
                val base = ctx.getString(R.string.shield_l_shape) + if (cnt >= 2) "×$cnt" else ""
                if (elemNames.isNotEmpty()) "$base·$elemNames" else base
            }
            "t_shape" -> {
                val cnt = (if (chip.paramInt > 0) chip.paramInt else 1).coerceIn(1, 3)
                val base = ctx.getString(R.string.shield_t_shape) + if (cnt >= 2) "×$cnt" else ""
                if (elemNames.isNotEmpty()) "$base·$elemNames" else base
            }
            "square_2x2" -> {
                val cnt = (if (chip.paramInt > 0) chip.paramInt else 1).coerceIn(1, 3)
                val base = ctx.getString(R.string.shield_sq_2x2) + if (cnt >= 2) "×$cnt" else ""
                if (elemNames.isNotEmpty()) "$base·$elemNames" else base
            }
            "square_3x3" -> {
                val cnt = (if (chip.paramInt > 0) chip.paramInt else 1).coerceIn(1, 2)
                val base = ctx.getString(R.string.shield_sq_3x3) + if (cnt >= 2) "×$cnt" else ""
                if (elemNames.isNotEmpty()) "$base·$elemNames" else base
            }
            "forbid_cross" -> ctx.getString(R.string.shield_forbid_cross)
            "all_columns_ameliorate" -> ctx.getString(R.string.shield_all_cols)
            "zero_trail_burning" -> {
                val tLen = chip.paramInt and 0xFF
                val maxH = (chip.paramInt ushr 8) and 0xFF
                val lenStr = ctx.getString(if (tLen == 6) R.string.ov_burn_len_6 else R.string.ov_burn_len_max)
                "${ctx.getString(R.string.burn_path_title)}·$lenStr·≤$maxH"
            }
            "step_limit" -> ctx.getString(R.string.shield_step_limit_fmt, chip.paramInt.coerceAtLeast(1))
            "exact_steps" -> ctx.getString(R.string.shield_exact_steps_fmt, chip.paramInt.coerceAtLeast(1))
            "step_range" -> {
                val lo = (chip.paramInt and 0xFF).coerceIn(1, 200)
                val hi = ((chip.paramInt ushr 8) and 0xFF).coerceIn(lo, 200)
                ctx.getString(R.string.shield_step_range_fmt, lo, hi)
            }
            "traffic_light" -> ctx.getString(R.string.shield_traffic_light)
            "trail_corrosion" -> ctx.getString(R.string.shield_trail_corrosion)
            "step_hurt_minimize" -> ctx.getString(R.string.shield_step_hurt)
            "char_orb_terrain" -> ctx.getString(R.string.shield_char_terrain)
            "weijian_burst" -> ctx.getString(R.string.shield_weijian_burst)
            else -> chip.label
        }
    }

    fun formatShieldVerdictLabel(ctx: Context, verdict: ShieldVerdict): String {
        val baseLabel = if (verdict.chip != null) {
            formatWaveChipLabel(ctx, verdict.chip!!)
        } else {
            val cnt = verdict.detailTag?.toIntOrNull() ?: 1
            when (verdict.chipId) {
                "traffic_light" -> ctx.getString(R.string.shield_traffic_light)
                "puzzle_shield" -> ctx.getString(R.string.puzzle_mode_normal)
                "starting_buoy_shield" -> ctx.getString(R.string.shield_starting_buoy)
                "board_custom_priority" -> ctx.getString(R.string.verdict_custom_priority_fmt, cnt)
                "board_custom_reserve" -> ctx.getString(R.string.verdict_custom_reserve_fmt, cnt)
                else -> verdict.chipId
            }
        }
        val prefix = when (verdict.status) {
            ShieldVerdictStatus.PASSED -> "✓"
            ShieldVerdictStatus.FAILED -> "✗"
            ShieldVerdictStatus.UNDETECTED -> "?"
        }
        val suffix = when (verdict.detailTag) {
            "missing_both" -> "(${ctx.getString(R.string.ov_verdict_missing_both)})"
            "missing_end" -> "(${ctx.getString(R.string.ov_verdict_missing_end)})"
            "missing_start" -> "(${ctx.getString(R.string.ov_verdict_missing_start)})"
            "missing_frame" -> "(${ctx.getString(R.string.ov_verdict_missing_frame)})"
            else -> ""
        }
        return "$prefix $baseLabel$suffix"
    }

    /**
     * Resolves localized name & description for built-in strategies (so even previously seeded Room DB rows
     * immediately update from old "队" names to "策略" AND translate cleanly across 简体 / 繁體 / English!).
     */
    fun displayPresetName(ctx: Context, preset: TeamBasePreset, isBuiltIn: Boolean): String {
        if (preset.id == "builtin_general") return ctx.getString(R.string.preset_general_name)
        if (!isBuiltIn) return preset.name
        return when (preset.id) {
            "builtin_two_match" -> ctx.getString(R.string.preset_two_match_name)
            "builtin_column_ameliorate" -> ctx.getString(R.string.preset_col_name)
            "builtin_char_orb" -> ctx.getString(R.string.preset_char_name)
            "builtin_weijian_burst" -> ctx.getString(R.string.preset_weijian_name)
            "pad_classic_general" -> ctx.getString(R.string.preset_pad_classic_general_name)
            "pad_classic_connect12" -> ctx.getString(R.string.preset_pad_classic_connect12_name)
            "pad_classic_row6" -> ctx.getString(R.string.preset_pad_classic_row6_name)
            "pad_classic_vdp_heartl" -> ctx.getString(R.string.preset_pad_classic_vdp_heartl_name)
            "pad_classic_multicolor" -> ctx.getString(R.string.preset_pad_classic_multicolor_name)
            "pad_classic_tpa_t" -> ctx.getString(R.string.preset_pad_classic_tpa_t_name)
            else -> preset.name
        }
    }

    fun displayPresetDesc(ctx: Context, preset: TeamBasePreset, isBuiltIn: Boolean): String {
        if (preset.id == "builtin_general") return ctx.getString(R.string.preset_general_desc)
        if (!isBuiltIn) return preset.description
        return when (preset.id) {
            "builtin_two_match" -> ctx.getString(R.string.preset_two_match_desc)
            "builtin_column_ameliorate" -> ctx.getString(R.string.preset_col_desc)
            "builtin_char_orb" -> ctx.getString(R.string.preset_char_desc)
            "builtin_weijian_burst" -> ctx.getString(R.string.preset_weijian_desc)
            "pad_classic_general" -> ctx.getString(R.string.preset_pad_classic_general_desc)
            "pad_classic_connect12" -> ctx.getString(R.string.preset_pad_classic_connect12_desc)
            "pad_classic_row6" -> ctx.getString(R.string.preset_pad_classic_row6_desc)
            "pad_classic_vdp_heartl" -> ctx.getString(R.string.preset_pad_classic_vdp_heartl_desc)
            "pad_classic_multicolor" -> ctx.getString(R.string.preset_pad_classic_multicolor_desc)
            "pad_classic_tpa_t" -> ctx.getString(R.string.preset_pad_classic_tpa_t_desc)
            else -> preset.description
        }
    }

    fun gameProfileLabel(ctx: Context, profile: com.autodora.next.model.GameProfile): String = when (profile) {
        com.autodora.next.model.GameProfile.TOS -> ctx.getString(R.string.game_profile_tos)
        com.autodora.next.model.GameProfile.PAD0 -> ctx.getString(R.string.game_profile_pad0)
        com.autodora.next.model.GameProfile.PAD_CLASSIC -> ctx.getString(R.string.game_profile_pad_classic)
    }

    fun targetShapeLabel(ctx: Context, shape: TargetShape): String = when (shape) {
        TargetShape.ANY -> ctx.getString(R.string.shape_default)
        TargetShape.SPLIT_3 -> ctx.getString(R.string.shape_split3)
        TargetShape.COUNT_2 -> ctx.getString(R.string.shape_2)
        TargetShape.COUNT_4 -> ctx.getString(R.string.shape_4)
        TargetShape.COUNT_5 -> ctx.getString(R.string.shape_5)
        TargetShape.COUNT_6 -> ctx.getString(R.string.shape_6)
        TargetShape.COUNT_7 -> ctx.getString(R.string.shape_7)
        TargetShape.COUNT_8 -> ctx.getString(R.string.shape_8)
        TargetShape.COUNT_9 -> ctx.getString(R.string.shape_9)
        TargetShape.ROW -> ctx.getString(R.string.shape_row)
        TargetShape.COLUMN -> ctx.getString(R.string.shape_col)
        TargetShape.CROSS -> ctx.getString(R.string.shape_cross)
        TargetShape.L_SHAPE -> ctx.getString(R.string.shape_l)
        TargetShape.T_SHAPE -> ctx.getString(R.string.shape_t)
        TargetShape.SQUARE_2X2 -> ctx.getString(R.string.shape_sq2x2)
        TargetShape.SQUARE_3X3 -> ctx.getString(R.string.shape_sq3x3)
        TargetShape.CLEAR_ALL -> ctx.getString(R.string.shape_all)
        TargetShape.CONNECT_10 -> ctx.getString(R.string.pad0_shape_connect10)
        TargetShape.CONNECT_12 -> ctx.getString(R.string.pad0_shape_connect12)
    }

    fun elementPriorityLabel(ctx: Context, prio: ElementPriority): String = when (prio) {
        ElementPriority.NORMAL -> ctx.getString(R.string.prio_normal)
        ElementPriority.HIGH -> ctx.getString(R.string.prio_high)
        ElementPriority.KEEP_AT_LEAST_ONE -> ctx.getString(R.string.prio_keep_one)
        ElementPriority.RESERVE -> ctx.getString(R.string.prio_reserve)
    }

    fun matchTimingLabel(ctx: Context, timing: MatchTiming): String = when (timing) {
        MatchTiming.ANY -> ctx.getString(R.string.timing_any)
        MatchTiming.MUST_FIRST_WAVE -> ctx.getString(R.string.timing_first)
        MatchTiming.FORBID_FIRST_WAVE_ALLOW_CASCADE -> ctx.getString(R.string.timing_stack)
        MatchTiming.FORBID_ALL -> ctx.getString(R.string.timing_forbid)
    }

    fun puzzleShapeLabel(ctx: Context, shapeId: Int): String = when (shapeId) {
        1 -> ctx.getString(R.string.puzzle_shape_l)
        2 -> ctx.getString(R.string.puzzle_shape_t)
        3 -> ctx.getString(R.string.puzzle_shape_cross)
        4 -> ctx.getString(R.string.puzzle_shape_sq)
        5 -> ctx.getString(R.string.puzzle_shape_rect)
        6 -> ctx.getString(R.string.puzzle_shape_u)
        else -> ctx.getString(R.string.puzzle_shape_auto)
    }

    fun formatBoardPolicyItem(ctx: Context, item: BoardAutoPolicyItem): String {
        val labelRes = when (item.code) {
            "burn" -> R.string.policy_burn
            "scorch" -> R.string.policy_scorch
            "sticky" -> R.string.policy_sticky
            "purgatory" -> R.string.policy_purgatory
            "bomb" -> R.string.policy_bomb
            "weathered" -> R.string.policy_weathered
            "electrified" -> R.string.policy_electrified
            "petrified" -> R.string.policy_petrified
            "frozen" -> R.string.policy_frozen
            "ice" -> R.string.policy_ice
            "blood_drain" -> R.string.policy_blood_drain
            "evil" -> R.string.policy_evil
            "luminous" -> R.string.policy_luminous
            "black_hole" -> R.string.policy_black_hole
            "bloodbath" -> R.string.policy_bloodbath
            "barrier" -> R.string.policy_barrier
            "shattered" -> R.string.policy_shattered
            "thorn" -> R.string.policy_thorn
            "miasma" -> R.string.policy_miasma
            "time_reduce" -> R.string.policy_time_reduce
            "mud" -> R.string.policy_mud
            "blessed" -> R.string.policy_blessed
            "music" -> R.string.policy_music
            "priority" -> R.string.policy_priority
            "reserve" -> R.string.policy_reserve
            else -> return "${item.code}×${item.count}"
        }
        return "${ctx.getString(labelRes)}×${item.count}"
    }

    fun elementBadgeArgb(elemIndex: Int): Int = when (elemIndex) {
        0 -> 0xFF1E88E5.toInt() // Water
        1 -> 0xFFE53935.toInt() // Fire
        2 -> 0xFF43A047.toInt() // Wood
        3 -> 0xFFF9A825.toInt() // Light
        4 -> 0xFF8E24AA.toInt() // Dark
        5 -> 0xFFEC407A.toInt() // Heart
        else -> 0xFF607D8B.toInt()
    }
}
