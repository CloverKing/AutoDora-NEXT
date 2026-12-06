package com.autodora.next.ui

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.autodora.next.R
import com.autodora.next.data.AppSettings
import com.autodora.next.data.TeamPresetRecord
import com.autodora.next.model.*

/**
 * P&D 0 Native Strategy Tab — delegates to [PadUnifiedStrategyTab] for 100% 6-drawer TOS grouping
 * & Floating Drawer parity (zero parenthetical labels; full TOS-grade `(?)` help on every drawer).
 */
@Composable
internal fun Pad0StrategyTab(
    settings: AppSettings,
    presets: List<TeamPresetRecord>,
    onUpdateSettings: ((AppSettings) -> AppSettings) -> Unit,
    onSavePreset: (TeamBasePreset, Boolean) -> Unit,
    onResetStrategy: () -> Unit,
    onShowHelp: (String, String) -> Unit
) {
    PadUnifiedStrategyTab(
        isClassic = false,
        settings = settings,
        presets = presets,
        onUpdateSettings = onUpdateSettings,
        onSavePreset = onSavePreset,
        onResetStrategy = onResetStrategy,
        onShowHelp = onShowHelp
    )
}

/**
 * P&D 0 Active Skill Automation Tab (replaces TOS Enemy Hub tab when in P&D 0 mode).
 * Identical compact drawer aesthetic & (?) help coverage.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun Pad0ActiveSkillTab(
    settings: AppSettings,
    onUpdateSettings: ((AppSettings) -> AppSettings) -> Unit,
    onShowHelp: (String, String) -> Unit
) {
    val ctx = LocalContext.current
    val skCfg = settings.pad0SkillConfig
    val enabledSlotsCount = skCfg.slots.count { it.enabled }

    fun updateSkillCfg(transform: (Pad0ActiveSkillConfig) -> Pad0ActiveSkillConfig) {
        onUpdateSettings { it.copy(pad0SkillConfig = transform(it.pad0SkillConfig)) }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 8.dp, vertical = 5.dp),
        verticalArrangement = Arrangement.spacedBy(5.dp)
    ) {
        // Card 1 (Purple): 自动主动技总控
        ColoredCollapsibleDrawerCard(
            title = stringResource(R.string.pad0_sec_skill_global),
            accentColor = DrawerAccentColors.Purple,
            summaryText = if (skCfg.autoCastEnabled) "$enabledSlotsCount/5" else stringResource(R.string.ov_card_none_set),
            highlighted = skCfg.autoCastEnabled,
            initialExpanded = true,
            onHelp = {
                onShowHelp(
                    ctx.getString(R.string.help_pad0_skills_title),
                    ctx.getString(R.string.help_pad0_skills_body)
                )
            }
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                CompactSwitchLine(
                    title = stringResource(R.string.pad0_sw_auto_skill),
                    checked = skCfg.autoCastEnabled,
                    onCheckedChange = { v -> updateSkillCfg { it.copy(autoCastEnabled = v) } }
                )
                CompactSwitchLine(
                    title = stringResource(R.string.pad0_sw_skill_confirm),
                    checked = skCfg.autoTapConfirmDialog,
                    onCheckedChange = { v -> updateSkillCfg { it.copy(autoTapConfirmDialog = v) } }
                )
                Text(
                    text = stringResource(R.string.pad0_skill_settle_fmt, skCfg.postCastSettleDelayMs.toInt()),
                    fontSize = 11.5.sp,
                    fontWeight = FontWeight.Medium,
                    color = MaterialTheme.colorScheme.onSurface
                )
                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(5.dp),
                    verticalArrangement = Arrangement.spacedBy(5.dp)
                ) {
                    listOf(600L, 950L, 1200L, 1600L).forEach { ms ->
                        CompactChoicePill(
                            label = "${ms}ms",
                            selected = skCfg.postCastSettleDelayMs == ms,
                            onClick = { updateSkillCfg { it.copy(postCastSettleDelayMs = ms) } }
                        )
                    }
                }
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                val curWave = settings.currentWaveFor(GameProfile.PAD0)
                NumericStepperRow(
                    label = stringResource(R.string.pad_current_wave_label),
                    valueText = "W$curWave",
                    onMinus = { onUpdateSettings { it.withCurrentWaveFor(GameProfile.PAD0, (curWave - 1).coerceIn(1, 20)) } },
                    onPlus = { onUpdateSettings { it.withCurrentWaveFor(GameProfile.PAD0, (curWave + 1).coerceIn(1, 20)) } }
                )
            }
        }

        // Card 2 (Indigo): 1-5 号位技能触发规则
        ColoredCollapsibleDrawerCard(
            title = stringResource(R.string.pad0_sec_skill_slots),
            accentColor = DrawerAccentColors.Indigo,
            summaryText = "$enabledSlotsCount/5",
            highlighted = enabledSlotsCount > 0,
            initialExpanded = true,
            onHelp = {
                onShowHelp(
                    ctx.getString(R.string.help_pad0_skills_title),
                    ctx.getString(R.string.help_pad0_skills_body)
                )
            }
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                val slots = if (skCfg.slots.size == 5) skCfg.slots else (1..5).map { idx ->
                    skCfg.slots.firstOrNull { it.slotIndex == idx } ?: Pad0SkillSlotRule(slotIndex = idx)
                }
                slots.forEachIndexed { idx, slot ->
                    fun updateSlot(transform: (Pad0SkillSlotRule) -> Pad0SkillSlotRule) {
                        updateSkillCfg { prev ->
                            val next = (if (prev.slots.size == 5) prev.slots else (1..5).map { sIdx ->
                                prev.slots.firstOrNull { it.slotIndex == sIdx } ?: Pad0SkillSlotRule(slotIndex = sIdx)
                            }).toMutableList()
                            next[idx] = transform(next[idx])
                            prev.copy(slots = next)
                        }
                    }

                    Surface(
                        shape = RoundedCornerShape(8.dp),
                        color = if (slot.enabled) MaterialTheme.colorScheme.secondaryContainer.copy(alpha = 0.45f)
                        else MaterialTheme.colorScheme.surfaceContainerHigh,
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Column(
                            modifier = Modifier.padding(horizontal = 8.dp, vertical = 6.dp),
                            verticalArrangement = Arrangement.spacedBy(5.dp)
                        ) {
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(6.dp)
                            ) {
                                Text(
                                    text = stringResource(R.string.pad0_slot_title_fmt, slot.slotIndex),
                                    fontSize = 12.sp,
                                    fontWeight = FontWeight.Bold,
                                    color = MaterialTheme.colorScheme.onSurface
                                )
                                CompactChoicePill(
                                    label = stringResource(R.string.pad0_slot_order_fmt, slot.castOrder),
                                    selected = slot.enabled,
                                    onClick = { updateSlot { it.copy(castOrder = (it.castOrder % 5) + 1) } }
                                )
                                Spacer(Modifier.weight(1f))
                                CompactChoicePill(
                                    label = stringResource(if (slot.enabled) R.string.pad_slot_enabled else R.string.pad_slot_disabled),
                                    selected = slot.enabled,
                                    onClick = {
                                        updateSlot {
                                            val nextEn = !it.enabled
                                            val nextTrig = if (nextEn && it.triggerType == Pad0SkillTriggerType.NONE) {
                                                Pad0SkillTriggerType.EVERY_TURN_LOOP
                                            } else it.triggerType
                                            it.copy(enabled = nextEn, triggerType = nextTrig)
                                        }
                                    }
                                )
                            }
                            if (slot.enabled) {
                                FlowRow(
                                    horizontalArrangement = Arrangement.spacedBy(4.dp),
                                    verticalArrangement = Arrangement.spacedBy(4.dp)
                                ) {
                                    listOf(
                                        Pad0SkillTriggerType.EVERY_TURN_LOOP to R.string.pad0_trig_loop,
                                        Pad0SkillTriggerType.MISSING_ELEMENT to R.string.pad0_trig_missing_elem,
                                        Pad0SkillTriggerType.MISSING_HEART to R.string.pad0_trig_missing_heart,
                                        Pad0SkillTriggerType.HAZARD_PRESENT to R.string.pad0_trig_hazard,
                                        Pad0SkillTriggerType.SPECIFIC_WAVE to R.string.pad0_trig_wave
                                    ).forEach { (tt, resId) ->
                                        CompactChoicePill(
                                            label = stringResource(resId),
                                            selected = slot.triggerType == tt,
                                            onClick = { updateSlot { it.copy(triggerType = tt) } }
                                        )
                                    }
                                }
                                when (slot.triggerType) {
                                    Pad0SkillTriggerType.MISSING_ELEMENT -> {
                                        Row(
                                            horizontalArrangement = Arrangement.spacedBy(4.dp),
                                            verticalAlignment = Alignment.CenterVertically
                                        ) {
                                            for (e in 0..4) {
                                                CompactChoicePill(
                                                    label = LocaleHelper.elementLabel(ctx, e),
                                                    selected = slot.targetElement == e,
                                                    onClick = { updateSlot { it.copy(targetElement = e) } }
                                                )
                                            }
                                            CompactChoicePill(
                                                label = "<${slot.minOrbThreshold}粒",
                                                selected = true,
                                                onClick = {
                                                    val nextT = when (slot.minOrbThreshold) {
                                                        3 -> 6
                                                        6 -> 9
                                                        9 -> 12
                                                        else -> 3
                                                    }
                                                    updateSlot { it.copy(minOrbThreshold = nextT) }
                                                }
                                            )
                                        }
                                    }
                                    Pad0SkillTriggerType.MISSING_HEART -> {
                                        Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                                            listOf(3, 5, 6, 9).forEach { thr ->
                                                CompactChoicePill(
                                                    label = "心<$thr",
                                                    selected = slot.minOrbThreshold == thr,
                                                    onClick = { updateSlot { it.copy(minOrbThreshold = thr) } }
                                                )
                                            }
                                        }
                                    }
                                    Pad0SkillTriggerType.HAZARD_PRESENT -> {
                                        FlowRow(
                                            horizontalArrangement = Arrangement.spacedBy(4.dp),
                                            verticalArrangement = Arrangement.spacedBy(4.dp)
                                        ) {
                                            listOf(
                                                Pad0HazardTriggerKind.ANY_HAZARD to R.string.pad0_haz_any,
                                                Pad0HazardTriggerKind.BOMB to R.string.pad0_haz_bomb,
                                                Pad0HazardTriggerKind.POISON to R.string.pad0_haz_poison,
                                                Pad0HazardTriggerKind.JAMMER to R.string.pad0_haz_jammer,
                                                Pad0HazardTriggerKind.LOCKED to R.string.pad0_haz_locked,
                                                Pad0HazardTriggerKind.BLIND to R.string.pad0_haz_blind,
                                                Pad0HazardTriggerKind.TAPE to R.string.pad0_haz_tape
                                            ).forEach { (hk, res) ->
                                                CompactChoicePill(
                                                    label = stringResource(res),
                                                    selected = slot.hazardKind == hk,
                                                    onClick = { updateSlot { it.copy(hazardKind = hk) } }
                                                )
                                            }
                                        }
                                    }
                                    Pad0SkillTriggerType.SPECIFIC_WAVE -> {
                                        Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                                            listOf(1, 2, 3, 4, 5).forEach { w ->
                                                CompactChoicePill(
                                                    label = "W$w",
                                                    selected = slot.targetWave == w,
                                                    onClick = { updateSlot { it.copy(targetWave = w) } }
                                                )
                                            }
                                        }
                                    }
                                    else -> Unit
                                }
                            }
                        }
                    }
                }
            }
        }
        Spacer(Modifier.height(6.dp))
    }
}
