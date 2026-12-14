package com.autodora.next.overlay

import android.content.Context
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.text.TextUtils
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import com.autodora.next.R
import com.autodora.next.model.*
import com.autodora.next.ui.OverlayPalette
import kotlin.math.roundToInt

sealed class BoardBrush(val id: String, val fallbackLabel: String, val labelRes: Int = 0) {
    data class PaintElement(val element: Element) : BoardBrush("el_${element.code}", PathOverlayView.elementShortZh(element))
    data object ToggleEnchanted : BoardBrush("var_ench", "强化+")
    data object ToggleWeakened : BoardBrush("var_weak", "弱化-")
    data object ToggleNail : BoardBrush("var_nail", "钉珠", R.string.pad_classic_brush_nail)
    data object ToggleComboDrop : BoardBrush("var_combo_drop", "枝豆", R.string.pad_classic_brush_combo_drop)
    data class ToggleRaceType(val race: RaceType, val textRes: Int, val fallback: String) :
        BoardBrush("race_${race.code}", fallback, textRes)
    data class ToggleExclusiveTileFlag(
        val flag: Int,
        val conflictFlag: Int,
        val textRes: Int,
        val fallback: String,
        val idSuffix: String = ""
    ) : BoardBrush("xflag_${flag}$idSuffix", fallback, textRes)
    data class ToggleTileFlag(val flag: Int, val tag: String, val textRes: Int = 0, val idSuffix: String = "") :
        BoardBrush("flag_${flag}$idSuffix", tag, textRes)
    data object SetStartingBuoy : BoardBrush("starting_buoy", "起动浮标", R.string.editor_brush_starting_buoy)
    data class ToggleHazard(val hazard: Int, val tag: String, val textRes: Int = 0) :
        BoardBrush("haz_$hazard", tag, textRes)
    data class ToggleExclusiveHazard(
        val hazard: Int,
        val conflictHazard: Int,
        val textRes: Int,
        val fallback: String
    ) : BoardBrush("xhaz_$hazard", fallback, textRes)
    data object ToggleCheckpoint : BoardBrush("checkpoint_seq", "顺序途经①~④", R.string.editor_brush_checkpoint)
    data object ClearMarkers : BoardBrush("clear_cell", "清除格标", R.string.editor_btn_clear_cell)

    fun resolveLabel(ctx: Context): String = if (labelRes != 0) ctx.getString(labelRes) else fallbackLabel
}

private data class BrushGroupSpec(
    val titleRes: Int,
    val helpTitleRes: Int,
    val helpBodyRes: Int,
    val accentColor: Int,
    val rows: List<List<BoardBrush>>,
    val isCustomOpsGroup: Boolean = false
) {
    val brushIds: Set<String> = rows.flatten().mapTo(HashSet()) { it.id }
}

private data class AccordionGroupViews(
    val index: Int,
    val spec: BrushGroupSpec,
    val box: LinearLayout,
    val headerRow: LinearLayout,
    val titleView: TextView,
    val activeBadge: TextView,
    val helpBtnView: TextView,
    val chevronView: TextView,
    val dividerView: View,
    val bodyContainer: LinearLayout
)

/**
 * Grouped, Single-Open Exclusive 6-Drawer Colored Accordion Brush Palette Panel for the 1:1 Interactive Board Editor.
 *
 * Groups:
 *  1. Indigo  — 珠色与珠型 (水/火/木/光/暗/心 + 强化+/弱化-)
 *  2. Purple  — 种族符石 (神族/魔族/人类/兽类/龙类/妖精/机械)
 *  3. Amber   — 拼图与起结有序 (拼图, 绿色漩涡, 红色漩涡, 起动浮标, 角色通行, 角色停放)
 *  4. Teal    — 符石状态 (全量官方符石状态)
 *  5. Crimson — 盘面地形 (燃烧/灼热/黑洞/血浴/碎裂/暴风)
 *  6. Blue    — 自定义操作 (必消此珠 / 保留不消 / 锁定不动 / 禁碰禁行 / 顺序途经①~④ / 禁止停手 / 格内禁消 / 指定起终点 + 跨回合锁定)
 */
class OverlayBoardEditorController(
    private val context: Context,
    private val onSaveEditedBoard: () -> Unit,
    private val onClearAllMarkers: () -> Unit,
    private val onClearCustomOpsOnly: () -> Unit = {},
    private val onToggleLockCustomOps: () -> Unit = {},
    private val onRescanLiveBoard: () -> Unit,
    private val onCloseEditor: () -> Unit,
    private val onShowDrawerHelp: ((String, String) -> Unit)? = null,
    private val onPanelHeightChanged: (() -> Unit)? = null,
    private val onManualHeightDrag: ((totalHeightPx: Int, finished: Boolean) -> Unit)? = null
) {
    val rootView: LinearLayout
    var activeBrush: BoardBrush = BoardBrush.PaintElement(Element.WATER)
        private set

    var isSavedState: Boolean = false
        private set
    private var isScanningState: Boolean = false
    private var lockCustomOpsAcrossTurns: Boolean = false
    private var currentGameProfile: GameProfile = GameProfile.TOS
    private var expandedGroupIdx: Int? = 0
    private var lctx: Context = context
    private var currentPalette: OverlayPalette? = null
    private var isDraggingResize: Boolean = false

    private val tosBrushGroups: List<BrushGroupSpec> = listOf(
        BrushGroupSpec(
            titleRes = R.string.editor_grp_orb,
            helpTitleRes = R.string.help_editor_orb_title,
            helpBodyRes = R.string.help_editor_orb_body,
            accentColor = ACCENT_INDIGO,
            rows = listOf(
                listOf(
                    BoardBrush.PaintElement(Element.WATER),
                    BoardBrush.PaintElement(Element.FIRE),
                    BoardBrush.PaintElement(Element.WOOD),
                    BoardBrush.PaintElement(Element.LIGHT),
                    BoardBrush.PaintElement(Element.DARK),
                    BoardBrush.PaintElement(Element.HEART)
                ),
                listOf(
                    BoardBrush.ToggleEnchanted,
                    BoardBrush.ToggleWeakened
                )
            )
        ),
        BrushGroupSpec(
            titleRes = R.string.editor_grp_race,
            helpTitleRes = R.string.help_editor_race_title,
            helpBodyRes = R.string.help_editor_race_body,
            accentColor = ACCENT_PURPLE,
            rows = listOf(
                listOf(
                    BoardBrush.ToggleRaceType(RaceType.GOD, R.string.race_god, "神族"),
                    BoardBrush.ToggleRaceType(RaceType.DEMON, R.string.race_demon, "魔族"),
                    BoardBrush.ToggleRaceType(RaceType.HUMAN, R.string.race_human, "人类"),
                    BoardBrush.ToggleRaceType(RaceType.BEAST, R.string.race_beast, "兽类")
                ),
                listOf(
                    BoardBrush.ToggleRaceType(RaceType.DRAGON, R.string.race_dragon, "龙类"),
                    BoardBrush.ToggleRaceType(RaceType.ELF, R.string.race_elf, "妖精"),
                    BoardBrush.ToggleRaceType(RaceType.MACHINA, R.string.race_machina, "机械")
                )
            )
        ),
        BrushGroupSpec(
            titleRes = R.string.editor_grp_shape,
            helpTitleRes = R.string.help_editor_shape_title,
            helpBodyRes = R.string.help_editor_shape_body,
            accentColor = ACCENT_AMBER,
            rows = listOf(
                listOf(
                    BoardBrush.ToggleTileFlag(TileFlagBits.PUZZLE_1, "拼图", R.string.editor_brush_puzzle),
                    BoardBrush.ToggleExclusiveTileFlag(
                        flag = TileFlagBits.START_ALLOWED,
                        conflictFlag = TileFlagBits.END_REQUIRED,
                        textRes = R.string.editor_brush_green_vortex,
                        fallback = "绿色漩涡"
                    ),
                    BoardBrush.ToggleExclusiveTileFlag(
                        flag = TileFlagBits.END_REQUIRED,
                        conflictFlag = TileFlagBits.START_ALLOWED,
                        textRes = R.string.editor_brush_red_vortex,
                        fallback = "红色漩涡"
                    )
                ),
                listOf(
                    BoardBrush.SetStartingBuoy,
                    BoardBrush.ToggleTileFlag(TileFlagBits.CHAR_ORB_PASS, "角色通行", R.string.editor_brush_char_pass),
                    BoardBrush.ToggleTileFlag(TileFlagBits.CHAR_ORB_END, "角色停放", R.string.editor_brush_char_end)
                )
            )
        ),
        BrushGroupSpec(
            titleRes = R.string.editor_grp_status,
            helpTitleRes = R.string.help_editor_status_title,
            helpBodyRes = R.string.help_editor_status_body,
            accentColor = ACCENT_TEAL,
            rows = listOf(
                listOf(
                    BoardBrush.ToggleHazard(HazardBits.WEATHERED, "风化"),
                    BoardBrush.ToggleHazard(HazardBits.ELECTRIFIED, "电击"),
                    BoardBrush.ToggleHazard(HazardBits.FROZEN, "冻结"),
                    BoardBrush.ToggleHazard(HazardBits.ICE_SEALED, "冰封"),
                    BoardBrush.ToggleHazard(HazardBits.PETRIFIED, "石化"),
                    BoardBrush.ToggleHazard(HazardBits.COAGULATED, "凝结")
                ),
                listOf(
                    BoardBrush.ToggleHazard(HazardBits.BLOOD_DRAIN, "化血"),
                    BoardBrush.ToggleHazard(HazardBits.BOMB, "炸弹"),
                    BoardBrush.ToggleHazard(HazardBits.FOAM, "泡沫"),
                    BoardBrush.ToggleHazard(HazardBits.EVIL_ENERGY, "邪能"),
                    BoardBrush.ToggleHazard(HazardBits.BLOOD_THORN, "刺血"),
                    BoardBrush.ToggleHazard(HazardBits.MAGIC_ORB, "魔力")
                ),
                listOf(
                    BoardBrush.ToggleHazard(HazardBits.LUMINOUS, "流光"),
                    BoardBrush.ToggleHazard(HazardBits.PURGATORY_FIRE, "炼狱"),
                    BoardBrush.ToggleHazard(HazardBits.THORN, "荆棘"),
                    BoardBrush.ToggleHazard(HazardBits.LOCKED_HURT, "锁定"),
                    BoardBrush.ToggleTileFlag(TileFlagBits.BLESSED_SHIELD, "加护留底", R.string.editor_brush_blessed),
                    BoardBrush.ToggleTileFlag(TileFlagBits.MUSIC_ORB, "音乐留底", R.string.editor_brush_music)
                )
            )
        ),
        BrushGroupSpec(
            titleRes = R.string.editor_grp_terrain,
            helpTitleRes = R.string.help_editor_terrain_title,
            helpBodyRes = R.string.help_editor_terrain_body,
            accentColor = ACCENT_CRIMSON,
            rows = listOf(
                listOf(
                    BoardBrush.ToggleTileFlag(TileFlagBits.BURNING_TILE, "燃烧"),
                    BoardBrush.ToggleTileFlag(TileFlagBits.SCORCHING_TILE, "灼热"),
                    BoardBrush.ToggleTileFlag(TileFlagBits.BLACK_HOLE, "黑洞"),
                    BoardBrush.ToggleTileFlag(TileFlagBits.END_FORBIDDEN, "血浴"),
                    BoardBrush.ToggleTileFlag(TileFlagBits.SHATTERED, "碎裂"),
                    BoardBrush.ToggleTileFlag(TileFlagBits.STORM, "暴风")
                ),
                listOf(
                    BoardBrush.ToggleTileFlag(TileFlagBits.STICKY_TILE, "黏腐", R.string.editor_brush_sticky),
                    BoardBrush.ToggleTileFlag(TileFlagBits.STICKY_TILE, "光牢", R.string.editor_brush_light_prison, idSuffix = "_laser"),
                    BoardBrush.ToggleTileFlag(TileFlagBits.MIASMA, "瘴气", R.string.editor_brush_miasma),
                    BoardBrush.ToggleTileFlag(TileFlagBits.BARRIER_FIRST_WAVE_ONLY, "结界", R.string.editor_brush_barrier),
                    BoardBrush.ToggleTileFlag(TileFlagBits.TIME_REDUCE, "缩时", R.string.editor_brush_time_reduce),
                    BoardBrush.ToggleTileFlag(TileFlagBits.MUD_SWAMP, "泥沼", R.string.editor_brush_mud)
                )
            )
        ),
        BrushGroupSpec(
            titleRes = R.string.editor_grp_custom_ops,
            helpTitleRes = R.string.help_editor_custom_ops_title,
            helpBodyRes = R.string.help_editor_custom_ops_body,
            accentColor = ACCENT_BLUE,
            isCustomOpsGroup = true,
            rows = listOf(
                listOf(
                    BoardBrush.ToggleExclusiveHazard(
                        hazard = HazardBits.PRIORITY,
                        conflictHazard = HazardBits.RESERVE,
                        textRes = R.string.editor_brush_must_clear,
                        fallback = "必消此珠"
                    ),
                    BoardBrush.ToggleExclusiveHazard(
                        hazard = HazardBits.RESERVE,
                        conflictHazard = HazardBits.PRIORITY,
                        textRes = R.string.editor_brush_keep_orb,
                        fallback = "保留不消"
                    ),
                    BoardBrush.ToggleHazard(HazardBits.LOCKED, "锁定不动", R.string.editor_brush_locked)
                ),
                listOf(
                    BoardBrush.ToggleTileFlag(TileFlagBits.NO_PASS, "禁碰禁行", R.string.editor_brush_no_pass),
                    BoardBrush.ToggleCheckpoint,
                    BoardBrush.ToggleTileFlag(TileFlagBits.SEALED_STONE, "格内禁消", R.string.editor_brush_sealed)
                ),
                listOf(
                    BoardBrush.ToggleTileFlag(TileFlagBits.END_FORBIDDEN, "禁止停手", R.string.editor_brush_no_stop, idSuffix = "_custom"),
                    BoardBrush.ToggleExclusiveTileFlag(
                        flag = TileFlagBits.START_ALLOWED,
                        conflictFlag = TileFlagBits.END_REQUIRED,
                        textRes = R.string.editor_brush_start_cell,
                        fallback = "指定起点",
                        idSuffix = "_custom"
                    ),
                    BoardBrush.ToggleExclusiveTileFlag(
                        flag = TileFlagBits.END_REQUIRED,
                        conflictFlag = TileFlagBits.START_ALLOWED,
                        textRes = R.string.editor_brush_end_cell,
                        fallback = "指定终点",
                        idSuffix = "_custom"
                    )
                )
            )
        )
    )

    private val pad0BrushGroups: List<BrushGroupSpec> by lazy {
        listOf(
            BrushGroupSpec(
                titleRes = R.string.pad0_editor_grp_basic,
                helpTitleRes = R.string.help_editor_orb_title,
                helpBodyRes = R.string.help_editor_orb_body,
                accentColor = ACCENT_INDIGO,
                rows = listOf(
                    listOf(
                        BoardBrush.PaintElement(Element.WATER),
                        BoardBrush.PaintElement(Element.FIRE),
                        BoardBrush.PaintElement(Element.WOOD),
                        BoardBrush.PaintElement(Element.LIGHT),
                        BoardBrush.PaintElement(Element.DARK),
                        BoardBrush.PaintElement(Element.HEART)
                    ),
                    listOf(
                        BoardBrush.ToggleEnchanted,
                        BoardBrush.ToggleHazard(HazardBits.PAD_MINUS, "减珠 -", R.string.pad0_brush_minus)
                    )
                )
            ),
            BrushGroupSpec(
                titleRes = R.string.pad0_editor_grp_special,
                helpTitleRes = R.string.help_pad0_editor_special_title,
                helpBodyRes = R.string.help_pad0_editor_special_body,
                accentColor = ACCENT_PURPLE,
                rows = listOf(
                    listOf(
                        BoardBrush.PaintElement(Element.JAMMER),
                        BoardBrush.PaintElement(Element.POISON),
                        BoardBrush.PaintElement(Element.MORTAL_POISON),
                        BoardBrush.PaintElement(Element.BOMB)
                    )
                )
            ),
            BrushGroupSpec(
                titleRes = R.string.pad0_editor_grp_gimmick,
                helpTitleRes = R.string.help_pad0_editor_gimmick_title,
                helpBodyRes = R.string.help_pad0_editor_gimmick_body,
                accentColor = ACCENT_AMBER,
                rows = listOf(
                    listOf(
                        BoardBrush.ToggleHazard(HazardBits.PAD_LOCKED, "锁定珠", R.string.pad0_brush_locked),
                        BoardBrush.ToggleHazard(HazardBits.PAD_BLIND, "暗闇珠", R.string.pad0_brush_blind),
                        BoardBrush.ToggleHazard(HazardBits.PAD_SUPER_BLIND, "超暗闇", R.string.pad0_brush_super_blind)
                    ),
                    listOf(
                        BoardBrush.ToggleHazard(HazardBits.THORN, "荆棘珠", R.string.pad0_brush_thorn),
                        BoardBrush.ToggleTileFlag(TileFlagBits.PAD_ROULETTE, "转盘格", R.string.pad0_brush_roulette)
                    )
                )
            ),
            BrushGroupSpec(
                titleRes = R.string.pad0_editor_grp_terrain,
                helpTitleRes = R.string.help_pad0_editor_terrain_title,
                helpBodyRes = R.string.help_pad0_editor_terrain_body,
                accentColor = ACCENT_CRIMSON,
                rows = listOf(
                    listOf(
                        BoardBrush.ToggleTileFlag(TileFlagBits.PAD_TAPE, "操作不可胶带", R.string.pad0_brush_tape),
                        BoardBrush.ToggleTileFlag(TileFlagBits.PAD_CLOUD, "云遮挡", R.string.pad0_brush_cloud)
                    )
                )
            ),
            tosBrushGroups.last() // Reuse identical Custom Ops (Blue) drawer!
        )
    }

    private val padClassicBrushGroups: List<BrushGroupSpec> by lazy {
        listOf(
            pad0BrushGroups[0],
            pad0BrushGroups[1],
            BrushGroupSpec(
                titleRes = R.string.pad0_editor_grp_gimmick,
                helpTitleRes = R.string.help_pad0_editor_gimmick_title,
                helpBodyRes = R.string.help_pad0_editor_gimmick_body,
                accentColor = ACCENT_AMBER,
                rows = listOf(
                    listOf(
                        BoardBrush.ToggleHazard(HazardBits.PAD_LOCKED, "锁定珠", R.string.pad0_brush_locked),
                        BoardBrush.ToggleHazard(HazardBits.PAD_BLIND, "暗闇珠", R.string.pad0_brush_blind),
                        BoardBrush.ToggleHazard(HazardBits.PAD_SUPER_BLIND, "超暗闇", R.string.pad0_brush_super_blind)
                    ),
                    listOf(
                        BoardBrush.ToggleHazard(HazardBits.THORN, "荆棘珠", R.string.pad0_brush_thorn),
                        BoardBrush.ToggleNail,
                        BoardBrush.ToggleComboDrop,
                        BoardBrush.ToggleTileFlag(TileFlagBits.PAD_ROULETTE, "转盘格", R.string.pad0_brush_roulette)
                    )
                )
            ),
            pad0BrushGroups[3],
            tosBrushGroups.last()
        )
    }

    private val brushGroups: List<BrushGroupSpec>
        get() = when (currentGameProfile) {
            GameProfile.PAD0 -> pad0BrushGroups
            GameProfile.PAD_CLASSIC -> padClassicBrushGroups
            GameProfile.TOS -> tosBrushGroups
        }

    private val allGroupBrushes: List<Pair<BoardBrush, Int>>
        get() = brushGroups.flatMap { grp ->
            grp.rows.flatten().map { brush -> brush to grp.accentColor }
        }

    private val brushButtons = LinkedHashMap<String, TextView>()
    private val accordionGroups = ArrayList<AccordionGroupViews>()
    private val groupsHost: LinearLayout
    private val titleLabel: TextView
    private val statusBadge: TextView
    private val hintLabel: TextView
    private val rescanBtn: TextView
    private val clearCellBrushBtn: TextView
    private val saveBoardBtn: TextView
    private val clearAllBtn: TextView
    private val exitBtn: TextView
    private val headerRowView: LinearLayout
    private val toolBarView: LinearLayout
    private val scrollView: ScrollView
    private val resizeHandleView: TextView
    private var maxScrollH: Int
    private var manualHeightPinned: Boolean = false
    private var lockCustomOpsBtn: TextView? = null
    private var clearCustomOpsBtn: TextView? = null

    init {
        val dm = context.resources.displayMetrics
        val panelWidth = minOf(dm.widthPixels - dp(16), dp(364))
        maxScrollH = (dm.heightPixels * 0.28f).toInt().coerceIn(dp(140), dp(280))

        rootView = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            visibility = View.GONE
            elevation = dp(4).toFloat()
            setPadding(dp(8), dp(5), dp(8), dp(5))
            layoutParams = LinearLayout.LayoutParams(
                panelWidth,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply {
                topMargin = dp(3)
                marginStart = dp(4)
            }
        }

        // Row 1 — Header: Title + State Badge + [保存版面] + [清除标记] + [✕]
        val header = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            )
        }
        titleLabel = TextView(context).apply {
            text = context.getString(R.string.editor_title)
            textSize = 11f
            typeface = Typeface.DEFAULT_BOLD
            setSingleLine(true)
            setPadding(0, 0, dp(5), 0)
        }
        header.addView(titleLabel)

        statusBadge = TextView(context).apply {
            text = context.getString(R.string.editor_badge_editing)
            textSize = 8.8f
            typeface = Typeface.DEFAULT_BOLD
            setSingleLine(true)
            setPadding(dp(5), dp(1), dp(5), dp(1))
        }
        header.addView(statusBadge)

        header.addView(View(context).apply {
            layoutParams = LinearLayout.LayoutParams(0, dp(1), 1f)
        })

        saveBoardBtn = makeHeaderBtn(context.getString(R.string.editor_btn_save)) { onSaveEditedBoard() }
        clearAllBtn = makeHeaderBtn(context.getString(R.string.editor_btn_clear)) { onClearAllMarkers() }
        exitBtn = makeHeaderBtn("✕", marginEndDp = 0, padH = 7) { onCloseEditor() }
        header.addView(saveBoardBtn)
        header.addView(clearAllBtn)
        header.addView(exitBtn)
        headerRowView = header
        rootView.addView(header)

        // Row 2 — Standalone Tool Bar: Workflow hint + 重新识盘 + 清除格标
        val toolBar = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply {
                topMargin = dp(3)
                bottomMargin = dp(4)
            }
        }
        hintLabel = TextView(context).apply {
            text = context.getString(R.string.editor_hint_auto_apply)
            textSize = 8.6f
            maxLines = 2
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply {
                marginEnd = dp(6)
            }
        }
        toolBar.addView(hintLabel)

        rescanBtn = makeHeaderBtn(
            label = context.getString(R.string.editor_btn_rescan),
            marginEndDp = 4,
            padH = 6
        ) {
            onRescanLiveBoard()
        }
        toolBar.addView(rescanBtn)

        clearCellBrushBtn = makeHeaderBtn(
            label = context.getString(R.string.editor_btn_clear_cell),
            marginEndDp = 0,
            padH = 6
        ) {
            activeBrush = BoardBrush.ClearMarkers
            refreshBrushStyles()
        }
        toolBar.addView(clearCellBrushBtn)
        toolBarView = toolBar
        rootView.addView(toolBar)

        val scroll = object : ScrollView(context) {
            override fun onMeasure(widthMeasureSpec: Int, heightMeasureSpec: Int) {
                val specMode = if (isDraggingResize) MeasureSpec.EXACTLY else MeasureSpec.AT_MOST
                val boundedH = MeasureSpec.makeMeasureSpec(maxScrollH, specMode)
                super.onMeasure(widthMeasureSpec, boundedH)
            }
        }.apply {
            isVerticalScrollBarEnabled = true
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            )
        }
        scrollView = scroll

        groupsHost = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            )
        }
        rebuildBrushAccordions()

        scroll.addView(groupsHost)
        rootView.addView(scroll)

        var dragStartRawY = 0f
        var dragStartTotalH = 0
        var lastDraggedTotalH = 0
        var lastTapUpMs = 0L
        var didMoveDrag = false
        resizeHandleView = TextView(context).apply {
            text = context.getString(R.string.ov_drag_resize_hint)
            textSize = 8.8f
            typeface = Typeface.DEFAULT_BOLD
            gravity = Gravity.CENTER
            setSingleLine(true)
            setPadding(dp(8), dp(2), dp(8), dp(2))
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                dp(19)
            ).apply {
                topMargin = dp(3)
            }
            setOnTouchListener { v, ev ->
                when (ev.actionMasked) {
                    MotionEvent.ACTION_DOWN -> {
                        v.parent?.requestDisallowInterceptTouchEvent(true)
                        dragStartRawY = ev.rawY
                        dragStartTotalH = rootView.height.takeIf { it > 0 } ?: (maxScrollH + dp(68))
                        lastDraggedTotalH = dragStartTotalH
                        didMoveDrag = false
                        true
                    }
                    MotionEvent.ACTION_MOVE -> {
                        val dy = (ev.rawY - dragStartRawY).roundToInt()
                        if (kotlin.math.abs(dy) > dp(2)) {
                            didMoveDrag = true
                            isDraggingResize = true
                        }
                        val screenMax = (context.resources.displayMetrics.heightPixels * 0.78f).toInt().coerceAtLeast(dp(220))
                        val targetTotalH = (dragStartTotalH + dy).coerceIn(dp(145), screenMax)
                        lastDraggedTotalH = targetTotalH
                        setMaxPanelHeight(targetTotalH, manualPinned = true)
                        onManualHeightDrag?.invoke(targetTotalH, false)
                        true
                    }
                    MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                        val wasDragging = isDraggingResize
                        isDraggingResize = false
                        if (wasDragging) scrollView.requestLayout()
                        val now = System.currentTimeMillis()
                        if (!didMoveDrag && (now - lastTapUpMs) < 350L) {
                            lastTapUpMs = 0L
                            manualHeightPinned = false
                            onManualHeightDrag?.invoke(0, true)
                        } else {
                            if (!didMoveDrag) lastTapUpMs = now
                            if (didMoveDrag) {
                                onManualHeightDrag?.invoke(lastDraggedTotalH, true)
                            }
                        }
                        true
                    }
                    else -> false
                }
            }
        }
        rootView.addView(resizeHandleView)
    }

    fun setGameProfile(profile: GameProfile) {
        if (currentGameProfile == profile) return
        currentGameProfile = profile
        expandedGroupIdx = 0
        activeBrush = BoardBrush.PaintElement(Element.WATER)
        rebuildBrushAccordions()
        currentPalette?.let { applyTheme(it) }
    }

    private fun rebuildBrushAccordions() {
        groupsHost.removeAllViews()
        accordionGroups.clear()
        brushButtons.clear()
        lockCustomOpsBtn = null
        clearCustomOpsBtn = null

        val activeCtx = lctx
        brushGroups.forEachIndexed { gIdx, group ->
            val groupBox = LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply {
                    bottomMargin = if (gIdx == brushGroups.lastIndex) 0 else dp(4)
                }
            }

            val gHdr = LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                setPadding(dp(7), dp(4), dp(7), dp(4))
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                )
                setOnClickListener {
                    expandedGroupIdx = if (expandedGroupIdx == gIdx) null else gIdx
                    refreshAccordionState()
                    onPanelHeightChanged?.invoke()
                }
            }
            gHdr.addView(View(context).apply {
                background = rounded(group.accentColor, dp(2).toFloat(), null)
                layoutParams = LinearLayout.LayoutParams(dp(3), dp(12)).apply { marginEnd = dp(6) }
            })
            val gTitle = TextView(context).apply {
                text = activeCtx.getString(group.titleRes)
                textSize = 9.8f
                typeface = Typeface.DEFAULT_BOLD
                setSingleLine(true)
            }
            gHdr.addView(gTitle)
            gHdr.addView(View(context).apply {
                layoutParams = LinearLayout.LayoutParams(0, dp(1), 1f)
            })
            val activeBadge = TextView(context).apply {
                textSize = 8.4f
                typeface = Typeface.DEFAULT_BOLD
                setSingleLine(true)
                setPadding(dp(5), dp(1), dp(5), dp(1))
                visibility = View.GONE
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply { marginEnd = dp(5) }
            }
            gHdr.addView(activeBadge)
            val helpBtn = TextView(context).apply {
                text = "?"
                textSize = 8.8f
                typeface = Typeface.DEFAULT_BOLD
                gravity = Gravity.CENTER
                layoutParams = LinearLayout.LayoutParams(dp(16), dp(16)).apply {
                    marginEnd = dp(5)
                }
                setOnClickListener {
                    onShowDrawerHelp?.invoke(
                        lctx.getString(group.helpTitleRes),
                        lctx.getString(group.helpBodyRes)
                    )
                }
            }
            gHdr.addView(helpBtn)
            val chevron = TextView(context).apply {
                text = if (expandedGroupIdx == gIdx) "▾" else "▸"
                textSize = 9.5f
                typeface = Typeface.DEFAULT_BOLD
                gravity = Gravity.CENTER
            }
            gHdr.addView(chevron)
            groupBox.addView(gHdr)

            val divider = View(context).apply {
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    dp(1)
                ).apply {
                    marginStart = dp(6)
                    marginEnd = dp(6)
                }
            }
            groupBox.addView(divider)

            val bodyContainer = LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(dp(6), dp(4), dp(6), dp(5))
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                )
            }

            group.rows.forEachIndexed { rIdx, rowBrushes ->
                val row = LinearLayout(context).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                    layoutParams = LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.MATCH_PARENT,
                        LinearLayout.LayoutParams.WRAP_CONTENT
                    ).apply {
                        bottomMargin = if (rIdx == group.rows.lastIndex && !group.isCustomOpsGroup) 0 else dp(3)
                    }
                }
                rowBrushes.forEachIndexed { bIdx, brush ->
                    val btn = makeGridBrushBtn(
                        label = brush.resolveLabel(activeCtx),
                        marginEndDp = if (bIdx == rowBrushes.lastIndex) 0 else 3
                    ) {
                        activeBrush = brush
                        refreshBrushStyles()
                    }
                    brushButtons[brush.id] = btn
                    row.addView(btn)
                }
                bodyContainer.addView(row)
            }

            if (group.isCustomOpsGroup) {
                val opsFooter = LinearLayout(context).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                    layoutParams = LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.MATCH_PARENT,
                        LinearLayout.LayoutParams.WRAP_CONTENT
                    ).apply { topMargin = dp(2) }
                }
                val lockBtn = makeGridBrushBtn(
                    label = activeCtx.getString(R.string.editor_lock_custom_ops),
                    marginEndDp = 4,
                    weight = 1.45f
                ) {
                    onToggleLockCustomOps()
                }
                val clrCustomBtn = makeGridBrushBtn(
                    label = activeCtx.getString(R.string.editor_clear_custom_ops),
                    marginEndDp = 0,
                    weight = 0.85f
                ) {
                    onClearCustomOpsOnly()
                }
                lockCustomOpsBtn = lockBtn
                clearCustomOpsBtn = clrCustomBtn
                opsFooter.addView(lockBtn)
                opsFooter.addView(clrCustomBtn)
                bodyContainer.addView(opsFooter)
            }

            groupBox.addView(bodyContainer)
            groupsHost.addView(groupBox)

            accordionGroups.add(
                AccordionGroupViews(
                    index = gIdx,
                    spec = group,
                    box = groupBox,
                    headerRow = gHdr,
                    titleView = gTitle,
                    activeBadge = activeBadge,
                    helpBtnView = helpBtn,
                    chevronView = chevron,
                    dividerView = divider,
                    bodyContainer = bodyContainer
                )
            )
        }
        refreshAccordionState()
        refreshBrushStyles()
    }

    fun setMaxPanelWidth(
        widthPx: Int,
        topMarginPx: Int = dp(3),
        marginStartPx: Int = dp(4),
        marginEndPx: Int = 0
    ) {
        val lp = (rootView.layoutParams as? LinearLayout.LayoutParams)
            ?: LinearLayout.LayoutParams(widthPx, LinearLayout.LayoutParams.WRAP_CONTENT)
        if (lp.width != widthPx || lp.topMargin != topMarginPx || lp.marginStart != marginStartPx || lp.marginEnd != marginEndPx) {
            lp.width = widthPx
            lp.topMargin = topMarginPx
            lp.marginStart = marginStartPx
            lp.marginEnd = marginEndPx
            rootView.layoutParams = lp
        }
    }

    fun setMaxPanelHeight(maxTotalHeightPx: Int, manualPinned: Boolean = this.manualHeightPinned) {
        val lpTop = (rootView.layoutParams as? LinearLayout.LayoutParams)?.topMargin ?: dp(3)
        val hdrH = headerRowView.height.takeIf { it > 0 } ?: dp(24)
        val tbLp = toolBarView.layoutParams as? LinearLayout.LayoutParams
        val tbH = (toolBarView.height.takeIf { it > 0 } ?: dp(24)) + (tbLp?.topMargin ?: dp(3)) + (tbLp?.bottomMargin ?: dp(4))
        val handleLp = resizeHandleView.layoutParams as? LinearLayout.LayoutParams
        val handleH = (resizeHandleView.height.takeIf { it > 0 } ?: dp(19)) + (handleLp?.topMargin ?: dp(3))
        val chromePx = lpTop + rootView.paddingTop + rootView.paddingBottom + hdrH + tbH + handleH
        val nextScrollH = (maxTotalHeightPx - chromePx).coerceAtLeast(dp(76))
        if (nextScrollH != maxScrollH || manualPinned != this.manualHeightPinned) {
            maxScrollH = nextScrollH
            this.manualHeightPinned = manualPinned
            scrollView.requestLayout()
            rootView.requestLayout()
        }
    }

    fun setLockCustomOpsState(locked: Boolean) {
        if (lockCustomOpsAcrossTurns != locked) {
            lockCustomOpsAcrossTurns = locked
            refreshCustomOpsFooter()
        }
    }

    fun applyTheme(palette: OverlayPalette, localizedContext: Context = context) {
        currentPalette = palette
        lctx = localizedContext
        val opaqueBg = Color.argb(
            248,
            Color.red(palette.containerBg),
            Color.green(palette.containerBg),
            Color.blue(palette.containerBg)
        )
        rootView.background = rounded(opaqueBg, dp(12).toFloat(), palette.containerStroke)
        titleLabel.text = lctx.getString(R.string.editor_title)
        titleLabel.setTextColor(palette.onSurface)
        hintLabel.setTextColor(palette.onSurfaceVariant)
        rescanBtn.text = lctx.getString(R.string.editor_btn_rescan)
        styleBtn(rescanBtn, palette.secondaryContainer, palette.onSecondaryContainer, palette.outline)
        clearAllBtn.text = lctx.getString(R.string.editor_btn_clear)
        styleBtn(clearAllBtn, palette.errorContainer, palette.onErrorContainer, null)
        styleBtn(exitBtn, palette.chipOffBg, palette.onSurfaceVariant, palette.chipOffStroke)
        resizeHandleView.text = lctx.getString(R.string.ov_drag_resize_hint)
        resizeHandleView.setTextColor(palette.onSurfaceVariant)
        resizeHandleView.background = rounded(palette.chipOffBg, dp(6).toFloat(), palette.chipOffStroke)

        refreshSaveStateChrome()
        refreshBrushStyles()
        refreshCustomOpsFooter()
    }

    private fun refreshCustomOpsFooter() {
        val p = currentPalette ?: return
        lockCustomOpsBtn?.let { btn ->
            val lbl = lctx.getString(R.string.editor_lock_custom_ops)
            btn.text = if (lockCustomOpsAcrossTurns) "🔒 $lbl" else lbl
            if (lockCustomOpsAcrossTurns) {
                styleBtn(btn, ACCENT_BLUE, Color.WHITE, Color.WHITE)
            } else {
                styleBtn(btn, p.chipOffBg, p.chipOffText, p.chipOffStroke)
            }
        }
        clearCustomOpsBtn?.let { btn ->
            btn.text = lctx.getString(R.string.editor_clear_custom_ops)
            styleBtn(btn, p.errorContainer, p.onErrorContainer, null)
        }
    }

    private fun refreshAccordionState() {
        val p = currentPalette ?: return
        val cardSurface = if (p.isDark) Color.rgb(34, 38, 46) else Color.WHITE
        for (grp in accordionGroups) {
            val accent = grp.spec.accentColor
            val r = Color.red(accent)
            val g = Color.green(accent)
            val b = Color.blue(accent)
            val isOpen = expandedGroupIdx == grp.index
            val hasActiveBrush = activeBrush.id in grp.spec.brushIds

            grp.titleView.text = lctx.getString(grp.spec.titleRes)
            grp.titleView.setTextColor(if (p.isDark) Color.WHITE else p.onSurface)
            grp.chevronView.text = if (isOpen) "▾" else "▸"
            grp.chevronView.setTextColor(accent)
            grp.helpBtnView.setTextColor(p.onSurfaceVariant)
            grp.helpBtnView.background = GradientDrawable().apply {
                shape = GradientDrawable.OVAL
                setColor(Color.argb(if (p.isDark) 44 else 24, r, g, b))
                setStroke(dp(1), Color.argb(if (p.isDark) 130 else 95, r, g, b))
            }

            if (hasActiveBrush) {
                val activeLbl = activeBrush.resolveLabel(lctx)
                grp.activeBadge.text = "●$activeLbl"
                grp.activeBadge.visibility = View.VISIBLE
                val badgeBg = Color.argb(if (p.isDark) 52 else 28, r, g, b)
                grp.activeBadge.setTextColor(accent)
                grp.activeBadge.background = rounded(badgeBg, dp(6).toFloat(), null)
            } else {
                grp.activeBadge.visibility = View.GONE
            }

            val borderAlpha = when {
                isOpen || hasActiveBrush -> if (p.isDark) 172 else 148
                else -> if (p.isDark) 84 else 64
            }
            val headerTint = Color.argb(if (p.isDark) 42 else 22, r, g, b)
            grp.box.background = rounded(cardSurface, dp(9).toFloat(), Color.argb(borderAlpha, r, g, b))
            grp.headerRow.background = if (isOpen) {
                topRounded(headerTint, dp(8).toFloat())
            } else {
                rounded(headerTint, dp(8).toFloat(), null)
            }
            grp.dividerView.setBackgroundColor(Color.argb(if (p.isDark) 56 else 36, r, g, b))
            grp.dividerView.visibility = if (isOpen) View.VISIBLE else View.GONE
            grp.bodyContainer.visibility = if (isOpen) View.VISIBLE else View.GONE
        }
    }

    fun setSavedState(saved: Boolean) {
        isSavedState = saved
        refreshSaveStateChrome()
    }

    fun setScanningState(scanning: Boolean) {
        if (isScanningState != scanning) {
            isScanningState = scanning
            refreshSaveStateChrome()
        }
    }

    fun markDirty() {
        if (isSavedState) {
            isSavedState = false
            refreshSaveStateChrome()
        }
    }

    private fun refreshSaveStateChrome() {
        val p = currentPalette ?: return
        if (isScanningState) {
            statusBadge.text = lctx.getString(R.string.editor_badge_scanning)
            val scanBg = if (p.isDark) Color.rgb(18, 56, 74) else Color.rgb(225, 245, 254)
            val scanFg = if (p.isDark) Color.rgb(128, 222, 234) else Color.rgb(1, 87, 155)
            val scanStroke = Color.rgb(0, 151, 167)
            styleBtn(statusBadge, scanBg, scanFg, scanStroke)
            saveBoardBtn.text = if (isSavedState) "✓ ${lctx.getString(R.string.editor_btn_save)}" else lctx.getString(R.string.editor_btn_save)
            styleBtn(saveBoardBtn, p.primary, p.onPrimary, null)
            hintLabel.text = lctx.getString(R.string.editor_hint_auto_apply)
        } else if (isSavedState) {
            statusBadge.text = "✓ ${lctx.getString(R.string.editor_badge_saved)}"
            val savedBg = if (p.isDark) Color.rgb(22, 62, 42) else Color.rgb(232, 245, 233)
            val savedFg = if (p.isDark) Color.rgb(129, 236, 172) else Color.rgb(27, 94, 32)
            val savedStroke = Color.rgb(46, 125, 50)
            styleBtn(statusBadge, savedBg, savedFg, savedStroke)
            saveBoardBtn.text = "✓ ${lctx.getString(R.string.editor_btn_save)}"
            styleBtn(saveBoardBtn, p.primaryContainer, p.onPrimaryContainer, p.primary)
            hintLabel.text = lctx.getString(R.string.editor_hint_saved)
        } else {
            statusBadge.text = lctx.getString(R.string.editor_badge_editing)
            val editBg = if (p.isDark) Color.rgb(66, 48, 16) else Color.rgb(255, 243, 224)
            val editFg = if (p.isDark) Color.rgb(255, 213, 79) else Color.rgb(230, 81, 0)
            val editStroke = Color.rgb(230, 118, 0)
            styleBtn(statusBadge, editBg, editFg, editStroke)
            saveBoardBtn.text = lctx.getString(R.string.editor_btn_save)
            styleBtn(saveBoardBtn, p.primary, p.onPrimary, null)
            hintLabel.text = lctx.getString(R.string.editor_hint_auto_apply)
        }
    }

    private fun refreshBrushStyles() {
        val p = currentPalette ?: return
        val clearSel = activeBrush == BoardBrush.ClearMarkers
        val clearLbl = BoardBrush.ClearMarkers.resolveLabel(lctx)
        clearCellBrushBtn.text = if (clearSel) "●$clearLbl" else clearLbl
        if (clearSel) {
            styleBtn(clearCellBrushBtn, ACCENT_SLATE, Color.WHITE, Color.WHITE)
        } else {
            styleBtn(clearCellBrushBtn, p.chipOffBg, p.onSurface, p.outline)
        }

        for ((b, accent) in allGroupBrushes) {
            val btn = brushButtons[b.id] ?: continue
            val selected = (b.id == activeBrush.id)
            val lbl = b.resolveLabel(lctx)
            if (b is BoardBrush.PaintElement) {
                val elemCol = PathOverlayView.elementColor(b.element)
                btn.text = if (selected) "●$lbl" else lbl
                btn.setTextColor(Color.WHITE)
                btn.background = rounded(
                    elemCol,
                    dp(7).toFloat(),
                    if (selected) Color.WHITE else Color.argb(95, 255, 255, 255),
                    strokePx = if (selected) dp(2) else dp(1)
                )
            } else {
                btn.text = if (selected) "●$lbl" else lbl
                if (selected) {
                    styleBtn(btn, accent, Color.WHITE, Color.WHITE)
                } else {
                    styleBtn(btn, p.chipOffBg, p.chipOffText, p.chipOffStroke)
                }
            }
        }
        refreshAccordionState()
    }

    fun applyActiveBrush(
        board: BoardState,
        row: Int,
        col: Int,
        portraitElements: List<Element> = emptyList()
    ): BoardState = applyBrushToBoard(board, activeBrush, row, col, portraitElements)

    private fun makeHeaderBtn(label: String, marginEndDp: Int = 4, padH: Int = 7, onClick: () -> Unit): TextView {
        return TextView(context).apply {
            text = label
            textSize = 9.2f
            typeface = Typeface.DEFAULT_BOLD
            setSingleLine(true)
            gravity = Gravity.CENTER
            setPadding(dp(padH), dp(2), dp(padH), dp(2))
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                dp(22)
            ).apply { marginEnd = dp(marginEndDp) }
            setOnClickListener { onClick() }
        }
    }

    private fun makeGridBrushBtn(
        label: String,
        marginEndDp: Int = 3,
        weight: Float = 1f,
        onClick: () -> Unit
    ): TextView {
        return TextView(context).apply {
            text = label
            textSize = 8.8f
            typeface = Typeface.DEFAULT_BOLD
            maxLines = 2
            gravity = Gravity.CENTER
            minHeight = dp(22)
            setPadding(dp(3), dp(3), dp(3), dp(3))
            layoutParams = LinearLayout.LayoutParams(
                0,
                LinearLayout.LayoutParams.WRAP_CONTENT,
                weight
            ).apply { marginEnd = dp(marginEndDp) }
            setOnClickListener { onClick() }
        }
    }

    private fun styleBtn(v: TextView, bg: Int, fg: Int, stroke: Int?) {
        v.setTextColor(fg)
        v.background = rounded(bg, dp(7).toFloat(), stroke)
    }

    private fun rounded(bg: Int, radius: Float, stroke: Int?, strokePx: Int = dp(1)) = GradientDrawable().apply {
        shape = GradientDrawable.RECTANGLE
        cornerRadius = radius
        setColor(bg)
        if (stroke != null) setStroke(strokePx, stroke)
    }

    private fun topRounded(bg: Int, radius: Float) = GradientDrawable().apply {
        shape = GradientDrawable.RECTANGLE
        cornerRadii = floatArrayOf(radius, radius, radius, radius, 0f, 0f, 0f, 0f)
        setColor(bg)
    }

    private fun dp(v: Int): Int = (v * context.resources.displayMetrics.density).toInt()

    companion object {
        private const val ACCENT_INDIGO = 0xFF3F51B5.toInt()
        private const val ACCENT_PURPLE = 0xFF7B1FA2.toInt()
        private const val ACCENT_AMBER = 0xFFE67600.toInt()
        private const val ACCENT_TEAL = 0xFF00897B.toInt()
        private const val ACCENT_CRIMSON = 0xFFD32F2F.toInt()
        private const val ACCENT_BLUE = 0xFF1976D2.toInt()
        private const val ACCENT_SLATE = 0xFF475569.toInt()

        const val CUSTOM_CELL_HAZARD_MASK: Int =
            HazardBits.PRIORITY or HazardBits.RESERVE or HazardBits.LOCKED
        const val CUSTOM_TILE_FLAG_MASK: Int =
            TileFlagBits.NO_PASS or TileFlagBits.CHECKPOINT or TileFlagBits.SEALED_STONE or
                TileFlagBits.START_ALLOWED or TileFlagBits.END_REQUIRED or TileFlagBits.END_FORBIDDEN

        fun hasCustomOps(board: BoardState): Boolean {
            if (board.orderedCheckpoints.isNotEmpty()) return true
            if (board.cells.any { (it.hazards and CUSTOM_CELL_HAZARD_MASK) != 0 }) return true
            return board.tileFlags.any { (it and CUSTOM_TILE_FLAG_MASK) != 0 }
        }

        fun clearCustomOpsFromBoard(board: BoardState): BoardState {
            return board.copy(
                cells = board.cells.map { it.copy(hazards = it.hazards and CUSTOM_CELL_HAZARD_MASK.inv()) },
                tileFlags = board.tileFlags.map { it and CUSTOM_TILE_FLAG_MASK.inv() },
                orderedCheckpoints = emptyList()
            )
        }

        fun mergeLockedCustomOpsOntoBoard(template: BoardState, freshBoard: BoardState): BoardState {
            if (template.cols != freshBoard.cols || template.rows != freshBoard.rows) return freshBoard
            val mergedCells = freshBoard.cells.mapIndexed { idx, c ->
                val customHaz = template.cells.getOrNull(idx)?.hazards?.and(CUSTOM_CELL_HAZARD_MASK) ?: 0
                if (customHaz == 0) c else c.copy(hazards = c.hazards or customHaz)
            }
            val mergedFlags = freshBoard.tileFlags.mapIndexed { idx, f ->
                val customFlg = template.tileFlags.getOrNull(idx)?.and(CUSTOM_TILE_FLAG_MASK) ?: 0
                f or customFlg
            }
            return freshBoard.copy(
                cells = mergedCells,
                tileFlags = mergedFlags,
                orderedCheckpoints = template.orderedCheckpoints.filter { it in freshBoard.cells.indices }
            )
        }

        fun applyBrushToBoard(
            board: BoardState,
            brush: BoardBrush,
            row: Int,
            col: Int,
            portraitElements: List<Element> = emptyList()
        ): BoardState {
            if (brush == BoardBrush.SetStartingBuoy) {
                if (col !in 0 until board.cols) return board
                val newFlags = board.tileFlags.toMutableList()
                for (i in newFlags.indices) {
                    newFlags[i] = newFlags[i] and TileFlagBits.START_ALLOWED.inv()
                }
                if (board.startingBuoyCol == col) {
                    return board.copy(
                        tileFlags = newFlags,
                        startingBuoyCol = -1,
                        startingBuoyElement = Element.UNKNOWN
                    )
                }
                val detectedEl = portraitElements.getOrNull(col)?.takeIf { it.isMatchable && it != Element.HEART }
                    ?: board.cellAt(0, col).element.takeIf { it.isMatchable && it != Element.HEART }
                    ?: Element.UNKNOWN
                return board.copy(
                    tileFlags = newFlags,
                    startingBuoyCol = col,
                    startingBuoyElement = detectedEl
                )
            }

            val idx = row * board.cols + col
            if (idx !in board.cells.indices) return board
            val newCells = board.cells.toMutableList()
            val newFlags = board.tileFlags.toMutableList()
            val newCheckpoints = board.orderedCheckpoints.toMutableList()
            val oldCell = newCells[idx]
            val oldFlags = newFlags[idx]
            var nextBuoyCol = board.startingBuoyCol
            var nextBuoyEl = board.startingBuoyElement

            when (brush) {
                is BoardBrush.PaintElement -> {
                    newCells[idx] = oldCell.copy(
                        element = brush.element,
                        hazards = oldCell.hazards and HazardBits.QUESTION.inv(),
                        confidence = 1.0f
                    )
                }
                BoardBrush.ToggleEnchanted -> {
                    val nextVar = if (oldCell.variant == Variant.ENCHANTED) Variant.NORMAL else Variant.ENCHANTED
                    newCells[idx] = oldCell.copy(variant = nextVar, race = RaceType.NONE)
                }
                BoardBrush.ToggleWeakened -> {
                    val nextVar = if (oldCell.variant == Variant.WEAKENED) Variant.NORMAL else Variant.WEAKENED
                    newCells[idx] = oldCell.copy(variant = nextVar, race = RaceType.NONE)
                }
                BoardBrush.ToggleNail -> {
                    val nextVar = if (oldCell.variant == Variant.NAIL) Variant.NORMAL else Variant.NAIL
                    newCells[idx] = oldCell.copy(variant = nextVar, race = RaceType.NONE)
                }
                BoardBrush.ToggleComboDrop -> {
                    val nextVar = if (oldCell.variant == Variant.COMBO_DROP) Variant.NORMAL else Variant.COMBO_DROP
                    newCells[idx] = oldCell.copy(variant = nextVar, race = RaceType.NONE)
                }
                is BoardBrush.ToggleRaceType -> {
                    if (oldCell.variant == Variant.RACE && oldCell.race == brush.race) {
                        newCells[idx] = oldCell.copy(variant = Variant.NORMAL, race = RaceType.NONE)
                    } else {
                        newCells[idx] = oldCell.copy(variant = Variant.RACE, race = brush.race)
                    }
                }
                is BoardBrush.ToggleExclusiveTileFlag -> {
                    val alreadySet = (oldFlags and brush.flag) != 0
                    for (i in newFlags.indices) {
                        newFlags[i] = newFlags[i] and brush.flag.inv()
                    }
                    if (!alreadySet) {
                        newFlags[idx] = (newFlags[idx] and brush.conflictFlag.inv()) or brush.flag
                        if (brush.flag == TileFlagBits.START_ALLOWED) {
                            nextBuoyCol = -1
                            nextBuoyEl = Element.UNKNOWN
                        }
                    }
                }
                is BoardBrush.ToggleTileFlag -> {
                    newFlags[idx] = oldFlags xor brush.flag
                }
                is BoardBrush.ToggleHazard -> {
                    newCells[idx] = oldCell.copy(hazards = oldCell.hazards xor brush.hazard)
                }
                is BoardBrush.ToggleExclusiveHazard -> {
                    val alreadySet = (oldCell.hazards and brush.hazard) != 0
                    val nextHaz = if (alreadySet) {
                        oldCell.hazards and brush.hazard.inv()
                    } else {
                        (oldCell.hazards and brush.conflictHazard.inv()) or brush.hazard
                    }
                    newCells[idx] = oldCell.copy(hazards = nextHaz)
                }
                BoardBrush.ToggleCheckpoint -> {
                    val existingPos = newCheckpoints.indexOf(idx)
                    if (existingPos >= 0) {
                        newCheckpoints.removeAt(existingPos)
                        newFlags[idx] = oldFlags and TileFlagBits.CHECKPOINT.inv()
                    } else {
                        if (newCheckpoints.size >= 4) {
                            val evicted = newCheckpoints.removeAt(0)
                            if (evicted in newFlags.indices) {
                                newFlags[evicted] = newFlags[evicted] and TileFlagBits.CHECKPOINT.inv()
                            }
                        }
                        newCheckpoints.add(idx)
                        newFlags[idx] = oldFlags or TileFlagBits.CHECKPOINT
                    }
                }
                BoardBrush.ClearMarkers -> {
                    newCells[idx] = oldCell.copy(
                        variant = Variant.NORMAL,
                        race = RaceType.NONE,
                        hazards = HazardBits.NONE
                    )
                    newFlags[idx] = TileFlagBits.NONE
                    newCheckpoints.remove(idx)
                    if (row == 0 && col == nextBuoyCol) {
                        nextBuoyCol = -1
                        nextBuoyEl = Element.UNKNOWN
                    }
                }
                BoardBrush.SetStartingBuoy -> Unit
            }
            return board.copy(
                cells = newCells,
                tileFlags = newFlags,
                orderedCheckpoints = newCheckpoints,
                startingBuoyCol = nextBuoyCol,
                startingBuoyElement = nextBuoyEl
            )
        }
    }
}
