package com.autodora.next.data

import com.autodora.next.model.*
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import java.util.UUID

data class TeamPresetRecord(
    val preset: TeamBasePreset,
    val isBuiltIn: Boolean,
    val updatedAtMs: Long
)

class TeamPresetRepository(private val dao: TeamPresetDao) {

    private val json = Json {
        ignoreUnknownKeys = true
        encodeDefaults = true
    }

    private val initScope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    init {
        initScope.launch {
            seedBuiltInsIfNeeded()
        }
    }

    fun observePresets(): Flow<List<TeamPresetRecord>> {
        return dao.observeAll().map { entities ->
            entities.map { e ->
                val cfg = runCatching { json.decodeFromString<RuleConfig>(e.ruleConfigJson) }
                    .getOrElse { RuleConfig() }
                TeamPresetRecord(
                    preset = TeamBasePreset(
                        id = e.id,
                        name = e.name,
                        description = e.description,
                        baseConfig = cfg,
                        gameProfile = GameProfile.fromCode(e.gameProfile)
                    ),
                    isBuiltIn = e.isBuiltIn,
                    updatedAtMs = e.updatedAtMs
                )
            }
        }
    }

    fun observePresetsForGame(profile: GameProfile): Flow<List<TeamPresetRecord>> {
        return observePresets().map { list -> list.filter { it.preset.gameProfile == profile } }
    }

    suspend fun getById(id: String): TeamBasePreset? {
        val e = dao.getById(id) ?: return null
        val cfg = runCatching { json.decodeFromString<RuleConfig>(e.ruleConfigJson) }
            .getOrElse { RuleConfig() }
        return TeamBasePreset(e.id, e.name, e.description, cfg, GameProfile.fromCode(e.gameProfile))
    }

    suspend fun savePreset(preset: TeamBasePreset, isBuiltIn: Boolean = false) {
        dao.upsert(
            TeamPresetEntity(
                id = preset.id.ifBlank { "custom_${UUID.randomUUID().toString().take(8)}" },
                name = preset.name.trim().ifBlank { "未命名策略" },
                description = preset.description.trim(),
                ruleConfigJson = json.encodeToString(preset.baseConfig),
                isBuiltIn = isBuiltIn,
                updatedAtMs = System.currentTimeMillis(),
                gameProfile = preset.gameProfile.code
            )
        )
    }

    suspend fun duplicatePreset(source: TeamBasePreset): String {
        val newId = "custom_${UUID.randomUUID().toString().take(8)}"
        savePreset(
            source.copy(
                id = newId,
                name = "${source.name} 副本"
            ),
            isBuiltIn = false
        )
        return newId
    }

    suspend fun deleteCustomPreset(id: String) {
        dao.deleteCustom(id)
    }

    suspend fun seedBuiltInsIfNeeded() {
        // Prune retired legacy built-in presets so only the single Default Strategy remains pre-seeded
        dao.deleteByIds(RETIRED_BUILTIN_IDS)
        dao.renameIfExact(ID_GENERAL, "通用高连击策略", "默认策略")

        val now = System.currentTimeMillis()
        val builtIns = defaultBuiltInPresets().mapIndexed { index, preset ->
            TeamPresetEntity(
                id = preset.id,
                name = preset.name,
                description = preset.description,
                ruleConfigJson = json.encodeToString(preset.baseConfig),
                isBuiltIn = true,
                updatedAtMs = now - index * 1000L,
                gameProfile = preset.gameProfile.code
            )
        }
        dao.insertAllIgnore(builtIns)
    }

    companion object {
        const val ID_GENERAL = "builtin_general"
        const val ID_PAD0_GENERAL = "pad0_general"
        const val ID_PAD0_TPA4 = "pad0_tpa4"
        const val ID_PAD0_CONNECT6 = "pad0_connect6"
        const val ID_PAD0_MULTICOLOR = "pad0_multicolor"
        const val ID_PAD0_VDP_3X3 = "pad0_vdp_3x3"
        const val ID_PAD0_ROW_CONNECT = "pad0_row_connect"
        const val ID_PAD_CLASSIC_GENERAL = "pad_classic_general"
        const val ID_PAD_CLASSIC_ROW6 = "pad_classic_row6"
        const val ID_PAD_CLASSIC_CONNECT12 = "pad_classic_connect12"
        const val ID_PAD_CLASSIC_VDP_HEARTL = "pad_classic_vdp_heartl"
        const val ID_PAD_CLASSIC_MULTICOLOR = "pad_classic_multicolor"
        const val ID_PAD_CLASSIC_TPA_T = "pad_classic_tpa_t"
        private val RETIRED_BUILTIN_IDS = listOf(
            "builtin_two_match",
            "builtin_column_ameliorate",
            "builtin_char_orb",
            "builtin_weijian_burst"
        )

        fun create(context: android.content.Context): TeamPresetRepository =
            TeamPresetRepository(AutoDoraDatabase.getInstance(context).teamPresetDao())

        fun defaultBuiltInPresets(): List<TeamBasePreset> = listOf(
            TeamBasePreset(
                id = ID_GENERAL,
                name = "默认策略",
                description = "标准 3 消 · 八向斜转 · 强化珠优先 · 兼顾高连击与稳健手数",
                baseConfig = RuleConfig(
                    allowDiagonalMove = true,
                    preferEnchanted = true,
                    fourPlusPolicy = FourPlusPolicy.MAX_COMBO
                ),
                gameProfile = GameProfile.TOS
            ),
            TeamBasePreset(
                id = ID_PAD0_GENERAL,
                name = "P&D 0 通用高连击",
                description = "高连击优先 · 4向稳健防卡角 · 必消爆弹 · 避毒/猛毒 · L字自动解锁",
                baseConfig = RuleConfig(
                    allowDiagonalMove = false,
                    preferEnchanted = true,
                    fourPlusPolicy = FourPlusPolicy.MAX_COMBO,
                    pad0Mode = true,
                    pad0MustClearBombs = true,
                    pad0AvoidPoison = true,
                    pad0AvoidMortalPoison = true,
                    pad0JammerPolicy = 1,
                    pad0PreferLUnlock = true,
                    pad0AvoidRouletteMatches = true,
                    pad0RouletteExtractEnabled = true
                ),
                gameProfile = GameProfile.PAD0
            ),
            TeamBasePreset(
                id = ID_PAD0_TPA4,
                name = "P&D 0 4珠TPA高连击",
                description = "保底 ≥7C + 精准 4 珠 2体攻撃 3.5× · 余珠切 3 冲连击 · 必消爆弹 · 避毒",
                baseConfig = RuleConfig(
                    allowDiagonalMove = false,
                    preferEnchanted = true,
                    minTotalCombo = 7,
                    pad0Mode = true,
                    pad0DamageStyle = Pad0DamageStyle.TPA_4_COMBO,
                    pad0MustClearBombs = true,
                    pad0AvoidPoison = true,
                    pad0AvoidMortalPoison = true,
                    pad0JammerPolicy = 1,
                    pad0PreferLUnlock = true,
                    pad0AvoidRouletteMatches = true,
                    pad0RouletteExtractEnabled = true
                ),
                gameProfile = GameProfile.PAD0
            ),
            TeamBasePreset(
                id = ID_PAD0_CONNECT6,
                name = "P&D 0 6+连消保连击",
                description = "保底 ≥7C + 任意 6+ 连消触发 1.3^N 乘算倍率 · 余珠自动切 3 · 必消爆弹 · 避毒",
                baseConfig = RuleConfig(
                    allowDiagonalMove = false,
                    preferEnchanted = true,
                    minTotalCombo = 7,
                    pad0Mode = true,
                    pad0DamageStyle = Pad0DamageStyle.CONNECT_6_COMBO,
                    pad0MustClearBombs = true,
                    pad0AvoidPoison = true,
                    pad0AvoidMortalPoison = true,
                    pad0JammerPolicy = 1,
                    pad0PreferLUnlock = true,
                    pad0AvoidRouletteMatches = true,
                    pad0RouletteExtractEnabled = true
                ),
                gameProfile = GameProfile.PAD0
            ),
            TeamBasePreset(
                id = ID_PAD0_MULTICOLOR,
                name = "P&D 0 多色觉醒队",
                description = "5色全消触发多色倍率 · 4向稳健防卡角 · L字解锁 · 必消爆弹 · 避毒",
                baseConfig = RuleConfig(
                    goalMode = StrategyGoalMode.N_COLOR_BALANCE,
                    goalParamN = 5,
                    minDistinctElements = 5,
                    allowDiagonalMove = false,
                    preferEnchanted = true,
                    pad0Mode = true,
                    pad0MustClearBombs = true,
                    pad0AvoidPoison = true,
                    pad0AvoidMortalPoison = true,
                    pad0JammerPolicy = 1,
                    pad0PreferLUnlock = true,
                    pad0RouletteExtractEnabled = true
                ),
                gameProfile = GameProfile.PAD0
            ),
            TeamBasePreset(
                id = ID_PAD0_VDP_3X3,
                name = "P&D 0 3×3贯通+心追打",
                description = "主色 3×3 无效贯通方块 + 心直排追打 · 4向稳健 · 必消爆弹 · 避毒",
                baseConfig = RuleConfig(
                    allowDiagonalMove = false,
                    preferEnchanted = true,
                    shapeShield = ShapeShieldRule(requireSquare3x3Count = 1),
                    pad0Mode = true,
                    pad0MustClearBombs = true,
                    pad0AvoidPoison = true,
                    pad0AvoidMortalPoison = true,
                    pad0RequireHeartColumnFua = true,
                    pad0PreferLUnlock = true,
                    pad0RouletteExtractEnabled = true
                ),
                gameProfile = GameProfile.PAD0
            ),
            TeamBasePreset(
                id = ID_PAD0_ROW_CONNECT,
                name = "P&D 0 横排/12连速刷",
                description = "主色 12+ 超连结/豆枝 · 4向稳健 · 必消爆弹 · 避毒",
                baseConfig = RuleConfig(
                    allowDiagonalMove = false,
                    preferEnchanted = true,
                    elementRules = List(6) { idx ->
                        if (idx == 1) ElementRule(targetShape = TargetShape.CONNECT_12, priority = ElementPriority.HIGH)
                        else ElementRule()
                    },
                    pad0Mode = true,
                    pad0MustClearBombs = true,
                    pad0AvoidPoison = true,
                    pad0AvoidMortalPoison = true,
                    pad0JammerPolicy = 1,
                    pad0RouletteExtractEnabled = true
                ),
                gameProfile = GameProfile.PAD0
            ),
            // --- Classic Puzzle & Dragons (パズル＆ドラゴンズ) Built-In Presets (Strictly Isolated) ---
            TeamBasePreset(
                id = ID_PAD_CLASSIC_GENERAL,
                name = "经典P&D 通用高连击",
                description = "7C/10C 切3高连击 · 8向顺滑斜转 · 必消爆弹 · 避毒/猛毒 · 十字解超暗闇 · 优先消钉珠",
                baseConfig = RuleConfig(
                    allowDiagonalMove = true,
                    preferEnchanted = true,
                    fourPlusPolicy = FourPlusPolicy.MAX_COMBO,
                    padClassicMode = true,
                    padClassicDamageStyle = PadClassicDamageStyle.COMBO_FIRST,
                    padClassicCrossClearSuperBlind = true,
                    padClassicPrioritizeNail = true,
                    pad0MustClearBombs = true,
                    pad0AvoidPoison = true,
                    pad0AvoidMortalPoison = true,
                    pad0JammerPolicy = 1,
                    pad0PreferLUnlock = true,
                    pad0AvoidRouletteMatches = true,
                    pad0RouletteExtractEnabled = true
                ),
                gameProfile = GameProfile.PAD_CLASSIC
            ),
            TeamBasePreset(
                id = ID_PAD_CLASSIC_CONNECT12,
                name = "经典P&D 12连超连结速刷",
                description = "主色 ≥12 颗超つなげ消し強化 12× · 枝豆协同加C · 必消爆弹 · 避毒",
                baseConfig = RuleConfig(
                    allowDiagonalMove = true,
                    preferEnchanted = true,
                    padClassicMode = true,
                    padClassicDamageStyle = PadClassicDamageStyle.CONNECT_12_COMBO,
                    padClassicCrossClearSuperBlind = true,
                    padClassicPrioritizeNail = true,
                    pad0MustClearBombs = true,
                    pad0AvoidPoison = true,
                    pad0AvoidMortalPoison = true,
                    pad0JammerPolicy = 1,
                    pad0PreferLUnlock = true,
                    pad0RouletteExtractEnabled = true
                ),
                gameProfile = GameProfile.PAD_CLASSIC
            ),
            TeamBasePreset(
                id = ID_PAD_CLASSIC_ROW6,
                name = "经典P&D 横排列强队",
                description = "严格一整横排列強化 +20%/个 · 余珠切3冲连击 · 必消爆弹 · 避毒",
                baseConfig = RuleConfig(
                    allowDiagonalMove = true,
                    preferEnchanted = true,
                    padClassicMode = true,
                    padClassicDamageStyle = PadClassicDamageStyle.ROW_6_COMBO,
                    padClassicCrossClearSuperBlind = true,
                    padClassicPrioritizeNail = true,
                    pad0MustClearBombs = true,
                    pad0AvoidPoison = true,
                    pad0AvoidMortalPoison = true,
                    pad0JammerPolicy = 1,
                    pad0PreferLUnlock = true,
                    pad0RouletteExtractEnabled = true
                ),
                gameProfile = GameProfile.PAD_CLASSIC
            ),
            TeamBasePreset(
                id = ID_PAD_CLASSIC_VDP_HEARTL,
                name = "经典P&D 3×3贯通+心L盾",
                description = "主色 3×3 无效贯通 3.5× + 回復L字5%减伤盾 · 必消爆弹 · 避毒",
                baseConfig = RuleConfig(
                    allowDiagonalMove = true,
                    preferEnchanted = true,
                    padClassicMode = true,
                    padClassicDamageStyle = PadClassicDamageStyle.VDP_3X3_COMBO,
                    padClassicRequireHeartL = true,
                    padClassicCrossClearSuperBlind = true,
                    padClassicPrioritizeNail = true,
                    pad0MustClearBombs = true,
                    pad0AvoidPoison = true,
                    pad0AvoidMortalPoison = true,
                    pad0PreferLUnlock = true,
                    pad0RouletteExtractEnabled = true
                ),
                gameProfile = GameProfile.PAD_CLASSIC
            ),
            TeamBasePreset(
                id = ID_PAD_CLASSIC_MULTICOLOR,
                name = "经典P&D 五色多色觉醒",
                description = "5色全消触发多色倍率与破防 · 8向斜转 · 十字解超暗闇 · L字解锁 · 必消爆弹",
                baseConfig = RuleConfig(
                    goalMode = StrategyGoalMode.N_COLOR_BALANCE,
                    goalParamN = 5,
                    minDistinctElements = 5,
                    allowDiagonalMove = true,
                    preferEnchanted = true,
                    padClassicMode = true,
                    padClassicDamageStyle = PadClassicDamageStyle.COMBO_FIRST,
                    padClassicCrossClearSuperBlind = true,
                    padClassicPrioritizeNail = true,
                    pad0MustClearBombs = true,
                    pad0AvoidPoison = true,
                    pad0AvoidMortalPoison = true,
                    pad0JammerPolicy = 1,
                    pad0PreferLUnlock = true,
                    pad0RouletteExtractEnabled = true
                ),
                gameProfile = GameProfile.PAD_CLASSIC
            ),
            TeamBasePreset(
                id = ID_PAD_CLASSIC_TPA_T,
                name = "经典P&D 4珠TPA / T字队",
                description = "保底 ≥7C + 精准 4 珠 2体攻撃 2.2× 与解禁消潜觉 · 可随时切换 8× T字消",
                baseConfig = RuleConfig(
                    allowDiagonalMove = true,
                    preferEnchanted = true,
                    minTotalCombo = 7,
                    padClassicMode = true,
                    padClassicDamageStyle = PadClassicDamageStyle.TPA_4_COMBO,
                    padClassicCrossClearSuperBlind = true,
                    padClassicPrioritizeNail = true,
                    pad0MustClearBombs = true,
                    pad0AvoidPoison = true,
                    pad0AvoidMortalPoison = true,
                    pad0JammerPolicy = 1,
                    pad0PreferLUnlock = true,
                    pad0RouletteExtractEnabled = true
                ),
                gameProfile = GameProfile.PAD_CLASSIC
            )
        )

        fun defaultBuiltInPresetsForGame(profile: GameProfile): List<TeamBasePreset> =
            defaultBuiltInPresets().filter { it.gameProfile == profile }

        /**
         * Returns the factory-default [RuleConfig] for [presetId] under [profile].
         * Built-in presets restore their exact factory recipe; custom presets restore the game's
         * clean general baseline (always preserving `pad0Mode` / `padClassicMode` and safety flags).
         */
        fun defaultBaseConfigFor(presetId: String, profile: GameProfile): RuleConfig {
            val builtIns = defaultBuiltInPresetsForGame(profile)
            return builtIns.firstOrNull { it.id == presetId }?.baseConfig
                ?: builtIns.firstOrNull()?.baseConfig
                ?: when (profile) {
                    GameProfile.TOS -> RuleConfig(
                        allowDiagonalMove = true,
                        preferEnchanted = true,
                        fourPlusPolicy = FourPlusPolicy.MAX_COMBO
                    )
                    GameProfile.PAD0 -> RuleConfig(
                        allowDiagonalMove = false,
                        preferEnchanted = true,
                        fourPlusPolicy = FourPlusPolicy.MAX_COMBO,
                        pad0Mode = true,
                        pad0MustClearBombs = true,
                        pad0AvoidPoison = true,
                        pad0AvoidMortalPoison = true,
                        pad0JammerPolicy = 1,
                        pad0PreferLUnlock = true,
                        pad0AvoidRouletteMatches = true,
                        pad0RouletteExtractEnabled = true
                    )
                    GameProfile.PAD_CLASSIC -> RuleConfig(
                        allowDiagonalMove = true,
                        preferEnchanted = true,
                        fourPlusPolicy = FourPlusPolicy.MAX_COMBO,
                        padClassicMode = true,
                        padClassicDamageStyle = PadClassicDamageStyle.COMBO_FIRST,
                        padClassicCrossClearSuperBlind = true,
                        padClassicPrioritizeNail = true,
                        pad0MustClearBombs = true,
                        pad0AvoidPoison = true,
                        pad0AvoidMortalPoison = true,
                        pad0JammerPolicy = 1,
                        pad0PreferLUnlock = true,
                        pad0AvoidRouletteMatches = true,
                        pad0RouletteExtractEnabled = true
                    )
                }
        }
    }
}
