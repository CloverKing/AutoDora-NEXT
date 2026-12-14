package com.autodora.next.overlay

import android.content.Context
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.text.TextUtils
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.widget.HorizontalScrollView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.SeekBar
import android.widget.TextView
import com.autodora.next.R
import com.autodora.next.data.*
import com.autodora.next.model.*
import com.autodora.next.touch.ActiveTouchBackend
import com.autodora.next.touch.Pad0TouchMode
import com.autodora.next.touch.SwipeSpeedPreset
import com.autodora.next.touch.TouchEngineMode
import com.autodora.next.touch.shizuku.ShizukuStatus
import com.autodora.next.ui.LocaleHelper
import com.autodora.next.ui.OverlayPalette
import kotlin.math.roundToInt

/**
 * In-Game 3-Tab Unified Floating Drawer mirroring the Launch App's 3-tab layout (快捷 | 策略 | 设置):
 *  - Tab 0: 快捷 (Quick tools: Board Paint, Clear Wave Shields, Hold-Replan, Nudge, Invert, Speed 4-Tier)
 *  - Tab 1: 策略 (100% Unified Strategy & Shields parity organized into a compact Preset Save/Load bar +
 *           6 visually distinct, color-accented, bordered accordion cards with live summary badges & crisp internal dividers!)
 *  - Tab 2: 设置 (System-level defaults: Preview-Confirm, System Steps & Compute slider, Core switches, Theme & Language)
 */
class OverlayTuningDrawerController(
    private val context: Context,
    private val onToggleBoardEditor: () -> Unit,
    private val onToggleWaveChip: (WaveShieldChip) -> Unit,
    private val onUpsertWaveChip: (WaveShieldChip) -> Unit,
    private val onClearWaveChips: () -> Unit,
    private val onResetStrategy: () -> Unit,
    private val onUpdateActivePresetConfig: ((RuleConfig) -> RuleConfig) -> Unit,
    private val onUpdateSettings: ((AppSettings) -> AppSettings) -> Unit,
    private val onManualScanEnemyNow: () -> Unit = {},
    private val onActivateStageScript: (StageWaveScript) -> Unit = {},
    private val onStepStageWave: (Int) -> Unit = {},
    private val onDeactivateStageScript: () -> Unit = {},
    private val onRestoreBypassedSkill: (BypassedEnemySkill) -> Unit = {},
    private val onSwitchGameProfile: (GameProfile) -> Unit = {},
    private val onCastPad0SkillsNow: () -> Unit = {},
    private val onShowDrawerHelp: ((String, String) -> Unit)? = null,
    private val onPanelHeightChanged: (() -> Unit)? = null,
    private val onManualHeightDrag: ((totalHeightPx: Int, finished: Boolean) -> Unit)? = null,
    private val onClose: () -> Unit
) {
    val rootView: LinearLayout
    private val tabRow: LinearLayout
    private val scrollView: ScrollView
    private val contentHost: LinearLayout
    private val resizeHandleView: TextView
    private val tabButtons = ArrayList<TextView>()

    private var maxScrollH: Int
    private var manualHeightPinned: Boolean = false
    private var isDraggingResize: Boolean = false
    private var activeTab = 1 // Default directly to unified 策略 tab
    private var lctx: Context = context
    private var palette: OverlayPalette? = null
    private var settings: AppSettings = AppSettings()
    private var activePreset: TeamBasePreset = TeamPresetRepository.defaultBuiltInPresets().first()
    private var activeChips: List<WaveShieldChip> = emptyList()
    private var boardEditorOpen: Boolean = false
    private var hasSavedBoard: Boolean = false
    private var savedStageScripts: List<StageWaveScript> = emptyList()
    private var activeStageScript: StageWaveScript? = null
    private var activeStageWaveIndex: Int = 1
    private var bypassedGreySkills: List<BypassedEnemySkill> = emptyList()
    private var activeVisualHints: BoardVisualHints = BoardVisualHints()
    private var aiEngineStatusLabel: String = ""
    private var collectedTrainingSamples: Int = 0
    private var shizukuStatus: ShizukuStatus = ShizukuStatus()
    private var activeTouchBackend: ActiveTouchBackend = ActiveTouchBackend.ACCESSIBILITY
    private var stagePickerPage: Int = 0
    private var stageL1Filter: String = "ALL"

    // Exclusive single-open accordion expansion per tab (expanding one auto-collapses the others in that tab!)
    private var expandedShapeElemIdx: Int? = null
    private var expandedCondElemIdx: Int? = null
    private val expandedCardByTab = mutableMapOf<Int, Int?>(
        0 to 0, // Tab 0 (Quick): Card 0 open
        1 to 0, // Tab 1 (Strategy): Card 0 open
        2 to 0  // Tab 2 (Settings): Card 0 open
    )

    // Working numeric parameters synchronized with ActiveStrategyStore
    private var minTotalComboVal = 6
    private var maxTotalComboVal = 6
    private var minFirstComboVal = 5
    private var minFirstElemVal = 5
    private var exactTotalComboVal = 6
    private var exactFirstComboVal = 4
    private var wave1KindVal = 5
    private var parityFirstOnly = true
    private var secondWaveVal = 1
    private var secondWaveExact = false
    private var exactMultiOrbsVal = 5
    private var tempUpElem = Element.FIRE.code
    private var tempDownElem = Element.WATER.code
    private var tempDeltaVal = 0
    private var sameElemGroupsVal = 3
    private var sameElemTarget = -1
    private var equalElemsMask = (1 shl 3) or (1 shl 4)
    private var burstOrbsVal = 15
    private var maxElemOrbsVal = 5
    private var elemLimitMode = 0
    private var shapeShieldMode = 0
    private var lastAutoExpandedSig: String = ""
    private var digitalOrbsVal = 18
    private var stepLimitVal = 15
    private var exactStepsVal = 20
    private var stepRangeMinVal = 20
    private var stepRangeMaxVal = 25

    init {
        val density = context.resources.displayMetrics.density
        val maxDrawerW = (context.resources.displayMetrics.widthPixels * 0.92f).toInt().coerceAtMost((390 * density).toInt())
        maxScrollH = (context.resources.displayMetrics.heightPixels * 0.30f).toInt().coerceIn((150 * density).toInt(), (300 * density).toInt())

        rootView = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            visibility = View.GONE
            setPadding(dp(7), dp(5), dp(7), dp(6))
            layoutParams = LinearLayout.LayoutParams(maxDrawerW, LinearLayout.LayoutParams.WRAP_CONTENT).apply {
                topMargin = dp(3)
            }
        }

        // Top 3-Tab Bar (快捷 | 策略 | 设置) + Close
        tabRow = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(4) }
        }
        val tabResIds = listOf(
            R.string.ov_tab_quick,
            R.string.ov_tab_strategy,
            R.string.ov_tab_settings
        )
        tabResIds.forEachIndexed { idx, resId ->
            val tv = TextView(context).apply {
                text = lctx.getString(resId)
                textSize = 11.5f
                typeface = Typeface.DEFAULT_BOLD
                gravity = Gravity.CENTER
                setSingleLine(true)
                setPadding(dp(8), dp(4), dp(8), dp(4))
                layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply {
                    marginEnd = dp(4)
                }
                setOnClickListener {
                    activeTab = idx
                    rebuildContent(preserveScroll = false)
                    onPanelHeightChanged?.invoke()
                }
            }
            tabButtons.add(tv)
            tabRow.addView(tv)
        }
        val closeBtn = TextView(context).apply {
            text = "✕"
            textSize = 11f
            typeface = Typeface.DEFAULT_BOLD
            gravity = Gravity.CENTER
            setPadding(dp(8), dp(4), dp(8), dp(4))
            setOnClickListener { onClose() }
        }
        tabRow.addView(closeBtn)
        rootView.addView(tabRow)

        scrollView = object : ScrollView(context) {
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
        contentHost = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            )
        }
        scrollView.addView(contentHost)
        rootView.addView(scrollView)

        var dragStartRawY = 0f
        var dragStartTotalH = 0
        var lastDraggedTotalH = 0
        var lastTapUpMs = 0L
        var didMoveDrag = false
        resizeHandleView = TextView(context).apply {
            text = lctx.getString(R.string.ov_drag_resize_hint)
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
                        dragStartTotalH = rootView.height.takeIf { it > 0 } ?: (maxScrollH + dp(56))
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

    private fun s(resId: Int): String = lctx.getString(resId)
    private fun s(resId: Int, vararg args: Any): String = lctx.getString(resId, *args)

    fun setVisible(visible: Boolean) {
        rootView.visibility = if (visible) View.VISIBLE else View.GONE
        if (visible) rebuildContent(preserveScroll = true)
    }

    fun setMaxPanelWidth(widthPx: Int, topMarginPx: Int = dp(3)) {
        val lp = (rootView.layoutParams as? LinearLayout.LayoutParams)
            ?: LinearLayout.LayoutParams(widthPx, LinearLayout.LayoutParams.WRAP_CONTENT)
        if (lp.width != widthPx || lp.topMargin != topMarginPx) {
            lp.width = widthPx
            lp.topMargin = topMarginPx
            rootView.layoutParams = lp
        }
    }

    fun setMaxPanelHeight(maxTotalHeightPx: Int, manualPinned: Boolean = this.manualHeightPinned) {
        val lpTop = (rootView.layoutParams as? LinearLayout.LayoutParams)?.topMargin ?: dp(3)
        val tabH = tabRow.height.takeIf { it > 0 } ?: dp(28)
        val tabBottom = (tabRow.layoutParams as? LinearLayout.LayoutParams)?.bottomMargin ?: dp(4)
        val handleLp = resizeHandleView.layoutParams as? LinearLayout.LayoutParams
        val handleH = (resizeHandleView.height.takeIf { it > 0 } ?: dp(19)) + (handleLp?.topMargin ?: dp(3))
        val chromePx = lpTop + rootView.paddingTop + rootView.paddingBottom + tabH + tabBottom + handleH
        val nextScrollH = (maxTotalHeightPx - chromePx).coerceAtLeast(dp(76))
        if (nextScrollH != maxScrollH || manualPinned != this.manualHeightPinned) {
            maxScrollH = nextScrollH
            this.manualHeightPinned = manualPinned
            scrollView.requestLayout()
            rootView.requestLayout()
        }
    }

    fun updateData(
        palette: OverlayPalette,
        settings: AppSettings,
        activePreset: TeamBasePreset,
        activeChips: List<WaveShieldChip>,
        boardEditorOpen: Boolean = false,
        hasSavedBoard: Boolean = false,
        savedStageScripts: List<StageWaveScript> = emptyList(),
        activeStageScript: StageWaveScript? = null,
        activeStageWaveIndex: Int = 1,
        bypassedGreySkills: List<BypassedEnemySkill> = emptyList(),
        activeVisualHints: BoardVisualHints = BoardVisualHints(),
        aiEngineStatusLabel: String = "",
        collectedTrainingSamples: Int = 0,
        shizukuStatus: ShizukuStatus = ShizukuStatus(),
        activeTouchBackend: ActiveTouchBackend = ActiveTouchBackend.ACCESSIBILITY
    ) {
        this.lctx = LocaleHelper.localizedContext(context, settings.language)
        this.palette = palette
        this.settings = settings
        this.activePreset = activePreset
        this.activeChips = activeChips
        this.boardEditorOpen = boardEditorOpen
        this.hasSavedBoard = hasSavedBoard
        this.savedStageScripts = savedStageScripts
        this.activeStageScript = activeStageScript
        this.activeStageWaveIndex = activeStageWaveIndex
        this.bypassedGreySkills = bypassedGreySkills
        this.activeVisualHints = activeVisualHints
        this.aiEngineStatusLabel = aiEngineStatusLabel
        this.collectedTrainingSamples = collectedTrainingSamples
        this.shizukuStatus = shizukuStatus
        this.activeTouchBackend = activeTouchBackend

        val byId = activeChips.associateBy { it.id }
        byId["min_combo"]?.paramInt?.let { if (it in 1..15) minTotalComboVal = it }
        byId["max_combo"]?.paramInt?.let { if (it in 1..15) maxTotalComboVal = it }
        byId["min_first_combo"]?.paramInt?.let { if (it in 1..12) minFirstComboVal = it }
        byId["min_first_elem_combo"]?.paramInt?.let { if (it in 1..12) minFirstElemVal = it }
        byId["exact_combo"]?.paramInt?.let { if (it in 1..15) exactTotalComboVal = it }
        byId["exact_first_combo"]?.paramInt?.let { if (it in 1..12) exactFirstComboVal = it }
        (byId["wave1_same_kind"] ?: byId["wave1_distinct_kind"])?.paramInt?.let { if (it in 1..10) wave1KindVal = it }
        (byId["odd_combo"] ?: byId["even_combo"])?.let { parityFirstOnly = it.paramInt != 1 }
        byId["second_wave_combo"]?.paramInt?.let { p ->
            val v = p and 0xFF
            if (v in 1..6) secondWaveVal = v
            secondWaveExact = (p and 0x100) != 0
        }
        byId["exact_elem_orbs_shield"]?.paramInt?.let { if (it in 3..15) exactMultiOrbsVal = it }
        byId["temp_balance_shield"]?.let { c ->
            tempDeltaVal = c.paramInt.coerceIn(-10, 10)
            if (c.paramElementMask != 0) {
                tempUpElem = (c.paramElementMask and 0x0F).coerceIn(0, 5)
                tempDownElem = ((c.paramElementMask ushr 4) and 0x0F).coerceIn(0, 5)
            }
        }
        byId["same_elem_combos"]?.let {
            if (it.paramInt in 2..6) sameElemGroupsVal = it.paramInt
            sameElemTarget = if (it.paramElementMask != 0) {
                (0..5).firstOrNull { idx -> (it.paramElementMask and (1 shl idx)) != 0 } ?: -1
            } else -1
        }
        byId["equal_pair_light_dark"]?.paramElementMask?.let { m ->
            if ((m and 0x100) != 0 && Integer.bitCount(m and 0x3F) >= 2) {
                equalElemsMask = m and 0x3F
            } else if (m != 0) {
                val a = (m and 0x0F).coerceIn(0, 5)
                val b = ((m ushr 4) and 0x0F).coerceIn(0, 5)
                equalElemsMask = (1 shl a) or (1 shl b)
            }
        }
        byId["elem_burst_shield"]?.paramInt?.let { if (it in 3..30) burstOrbsVal = it }
        byId["max_element_orbs"]?.paramInt?.let { if (it in 0..30) maxElemOrbsVal = it }
        byId["digital_orb_count"]?.paramInt?.let { if (it in 6..30) digitalOrbsVal = it }
        byId["step_limit"]?.paramInt?.let { if (it in 2..60) stepLimitVal = it }
        byId["exact_steps"]?.paramInt?.let { if (it in 1..100) exactStepsVal = it }
        byId["step_range"]?.paramInt?.let { packed ->
            val lo = packed and 0xFF
            val hi = (packed ushr 8) and 0xFF
            if (lo in 1..200 && hi in lo..200) {
                stepRangeMinVal = lo
                stepRangeMaxVal = hi
            }
        }

        fun limitMaskOf(baseId: String): Int {
            var m = byId[baseId]?.paramElementMask ?: 0
            for (e in 0..5) if (byId.containsKey("${baseId}_$e")) m = m or (1 shl e)
            return m
        }
        val limitBaseIds = listOf(
            "anti_first_wave",
            "forbid_all",
            "clear_all_element",
            "keep_element_at_least_one",
            "unmatchable_elements"
        )
        val limitMasks = limitBaseIds.map { limitMaskOf(it) }
        if (limitMasks.getOrElse(elemLimitMode) { 0 } == 0) {
            val nextMode = limitBaseIds.indices.firstOrNull { idx ->
                limitMasks[idx] != 0 && byId[limitBaseIds[idx]]?.autoDetected == true
            } ?: limitMasks.indexOfFirst { it != 0 }.takeIf { it >= 0 }
            if (nextMode != null) {
                elemLimitMode = nextMode
            }
        }
        val shapeSyncIds = listOf("cross_shield", "l_shape", "t_shape", "square_2x2", "square_3x3")
        val shapeSyncActive = listOf(
            byId["forbid_cross"] == null && (byId["cross_shield"] != null || byId["cross_shield_2"] != null || byId["cross_shield_3"] != null),
            byId["l_shape"] != null,
            byId["t_shape"] != null,
            byId["square_2x2"] != null,
            byId["square_3x3"] != null
        )
        if (!shapeSyncActive.getOrElse(shapeShieldMode) { false }) {
            val nextShape = shapeSyncIds.indices.firstOrNull { idx ->
                shapeSyncActive[idx] && (if (idx == 0) WaveShieldCatalog.CROSS_EXCLUSIVE_IDS.any { byId[it]?.autoDetected == true } else byId[shapeSyncIds[idx]]?.autoDetected == true)
            } ?: shapeSyncActive.indexOfFirst { it }.takeIf { it >= 0 }
            if (nextShape != null) {
                shapeShieldMode = nextShape
            }
        }

        val autoChips = activeChips.filter { it.autoDetected }
        val autoSig = autoChips.sortedBy { it.id }
            .joinToString("|") { "${it.id}:${it.paramInt}:${it.paramElementMask}" }
        if (autoSig.isNotEmpty() && autoSig != lastAutoExpandedSig) {
            lastAutoExpandedSig = autoSig
            val autoIdSet = autoChips.map { it.id }.toSet()
            val targetCard = resolveStrategyCardForIds(autoIdSet)
            if (targetCard != null) {
                expandedCardByTab[1] = targetCard
            }
        } else if (autoSig.isEmpty()) {
            lastAutoExpandedSig = ""
        }

        if (rootView.visibility == View.VISIBLE) {
            rebuildContent(preserveScroll = true)
        } else {
            applyChromeTheme()
        }
    }

    private fun applyChromeTheme() {
        val p = palette ?: return
        val opaqueDrawerBg = Color.argb(248, Color.red(p.containerBg), Color.green(p.containerBg), Color.blue(p.containerBg))
        rootView.background = roundedBg(opaqueDrawerBg, dp(14).toFloat(), p.containerStroke)
        val showChipBadge = !settings.activeGameProfile.isPadFamily && activeChips.isNotEmpty()
        val tabTitles = listOf(
            s(R.string.ov_tab_quick),
            if (showChipBadge) "${s(R.string.ov_tab_strategy)}(${activeChips.size})" else s(R.string.ov_tab_strategy),
            s(R.string.ov_tab_settings)
        )
        tabButtons.forEachIndexed { idx, tv ->
            tv.text = tabTitles[idx]
            if (idx == activeTab) {
                styleChip(tv, p.primary, p.onPrimary, null)
            } else {
                styleChip(tv, p.chipOffBg, p.onSurfaceVariant, p.chipOffStroke)
            }
        }
        val closeView = tabRow.getChildAt(tabRow.childCount - 1) as? TextView
        closeView?.let { styleChip(it, p.chipOffBg, p.onSurfaceVariant, p.chipOffStroke) }
        resizeHandleView.text = s(R.string.ov_drag_resize_hint)
        resizeHandleView.setTextColor(p.onSurfaceVariant)
        resizeHandleView.background = roundedBg(p.chipOffBg, dp(6).toFloat(), p.chipOffStroke)
    }

    private fun rebuildContent(preserveScroll: Boolean = true) {
        val p = palette ?: return
        val savedScrollY = if (preserveScroll) scrollView.scrollY else 0
        applyChromeTheme()
        if (scrollView.layoutParams.height != LinearLayout.LayoutParams.WRAP_CONTENT) {
            scrollView.layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            )
        }
        contentHost.removeAllViews()
        when (activeTab) {
            0 -> buildQuickTab(p)
            1 -> when (settings.activeGameProfile) {
                GameProfile.PAD0 -> buildPadStrategyTab(p, isClassic = false)
                GameProfile.PAD_CLASSIC -> buildPadStrategyTab(p, isClassic = true)
                GameProfile.TOS -> buildUnifiedStrategyTab(p)
            }
            2 -> buildSettingsTab(p)
        }
        if (preserveScroll && savedScrollY > 0) {
            scrollView.post { scrollView.scrollTo(0, savedScrollY) }
        } else if (!preserveScroll) {
            scrollView.post { scrollView.scrollTo(0, 0) }
        }
    }

    // ==================== TAB 0: 快捷工具 (Single-Open Colored Accordions) ====================
    private fun buildQuickTab(p: OverlayPalette) {
        val isPad0 = settings.activeGameProfile == GameProfile.PAD0
        val isPadClassic = settings.activeGameProfile == GameProfile.PAD_CLASSIC
        val isPadFamily = settings.activeGameProfile.isPadFamily

        // Compact 3-Game Switcher Strip (TOS / P&D 0 / Classic P&D)
        val gameRow = hRow(bottomMarginDp = 4)
        gameRow.addView(makeToggle(s(R.string.game_profile_tos), settings.activeGameProfile == GameProfile.TOS, p, weight = 1f) {
            if (settings.activeGameProfile != GameProfile.TOS) onSwitchGameProfile(GameProfile.TOS)
        })
        gameRow.addView(makeToggle(s(R.string.game_profile_pad0), isPad0, p, weight = 1f) {
            if (!isPad0) onSwitchGameProfile(GameProfile.PAD0)
        })
        gameRow.addView(makeToggle(s(R.string.game_profile_pad_classic), isPadClassic, p, weight = 1f, marginEndDp = 0) {
            if (!isPadClassic) onSwitchGameProfile(GameProfile.PAD_CLASSIC)
        })
        contentHost.addView(gameRow)

        val activeBoardSpec = if (isPadClassic) settings.padClassicBoardSpec else settings.pad0BoardSpec

        // Card 0 (Indigo): Board Paint, Clear Shields & Manual Scan / P&D Quick Cast
        val q0Summary = buildList {
            if (boardEditorOpen) add(s(R.string.ov_editor))
            else if (hasSavedBoard) add(s(R.string.ov_saved_board_pill))
            if (isPadFamily) {
                add(when (activeBoardSpec) {
                    Pad0BoardSpec.AUTO -> s(R.string.pad0_spec_auto)
                    Pad0BoardSpec.GRID_6X5 -> s(R.string.pad0_spec_6x5)
                    Pad0BoardSpec.GRID_7X6 -> s(R.string.pad0_spec_7x6)
                    Pad0BoardSpec.GRID_5X4 -> s(R.string.pad0_spec_5x4)
                })
            } else {
                if (activeChips.isNotEmpty()) add(s(R.string.ov_clear_enemy_short, activeChips.size))
                if (activeVisualHints.hasMonochrome) add(s(R.string.ov_hint_monochrome_pill))
            }
        }.joinToString(" · ").ifEmpty { s(R.string.ov_card_none_set) }
        val q0HelpTitle = when {
            isPadClassic -> R.string.help_pad_classic_quick_tools_title
            isPad0 -> R.string.help_pad0_quick_tools_title
            else -> R.string.help_quick_tools_title
        }
        val q0HelpBody = when {
            isPadClassic -> R.string.help_pad_classic_quick_tools_body
            isPad0 -> R.string.help_pad0_quick_tools_body
            else -> R.string.help_quick_tools_body
        }
        val q0Highlight = boardEditorOpen || hasSavedBoard || (!isPadFamily && (activeChips.isNotEmpty() || activeVisualHints.hasAny()))
        addAccordionGroupCard(0, s(R.string.ov_tab_quick), q0Summary, q0Highlight, ACCENT_INDIGO, p, q0HelpTitle, q0HelpBody)?.let { quickBody ->
            val editorBtnLabel = if (hasSavedBoard && !boardEditorOpen) {
                "${s(R.string.ov_editor)} · ${s(R.string.editor_badge_saved)}"
            } else {
                s(R.string.ov_editor)
            }
            val actRow = hRow(bottomMarginDp = 4)
            actRow.addView(makeToggle(editorBtnLabel, boardEditorOpen || hasSavedBoard, p, weight = 1f) {
                onToggleBoardEditor()
            })
            if (isPadFamily) {
                actRow.addView(makeChip("⚡ ${s(R.string.pad0_btn_cast_skills_now)}", weight = 1f, marginEndDp = 0) {
                    onCastPad0SkillsNow()
                }.also {
                    styleChip(it, p.primaryContainer, p.onPrimaryContainer, p.primary)
                })
                quickBody.addView(actRow)

                quickBody.addView(makeSubLabel(s(R.string.pad0_board_spec_label), p))
                val specRow = hRow(bottomMarginDp = 0)
                listOf(
                    Pad0BoardSpec.AUTO to R.string.pad0_spec_auto,
                    Pad0BoardSpec.GRID_6X5 to R.string.pad0_spec_6x5,
                    Pad0BoardSpec.GRID_7X6 to R.string.pad0_spec_7x6,
                    Pad0BoardSpec.GRID_5X4 to R.string.pad0_spec_5x4
                ).forEachIndexed { idx, (spec, resId) ->
                    specRow.addView(makeToggle(s(resId), activeBoardSpec == spec, p, weight = 1f, marginEndDp = if (idx == 3) 0 else 3) {
                        onUpdateSettings {
                            if (isPadClassic) it.copy(padClassicBoardSpec = spec) else it.copy(pad0BoardSpec = spec)
                        }
                    })
                }
                quickBody.addView(specRow)
            } else {
                actRow.addView(makeChip(s(R.string.ov_clear_enemy_short, activeChips.size), weight = 1f, marginEndDp = 0) {
                    onClearWaveChips()
                }.also {
                    styleChip(it, p.errorContainer, p.onErrorContainer, null)
                })
                quickBody.addView(actRow)

                val scanRow = hRow(bottomMarginDp = 0)
                scanRow.addView(makeChip("✦ ${s(R.string.ov_btn_scan_enemy_now)}", weight = 1f, marginEndDp = 0) {
                    onManualScanEnemyNow()
                }.also {
                    styleChip(it, p.primaryContainer, p.onPrimaryContainer, p.primary)
                })
                quickBody.addView(scanRow)
            }
        }

        if (isPadFamily) {
            val autoCastOn = if (isPadClassic) settings.padClassicSkillConfig.autoCastEnabled else settings.pad0SkillConfig.autoCastEnabled
            val autoConfirmOn = if (isPadClassic) settings.padClassicSkillConfig.autoTapConfirmDialog else settings.pad0SkillConfig.autoTapConfirmDialog
            val p1Summary = buildList {
                if (autoCastOn) add(s(R.string.nav_pad0_skills))
                if (activePreset.baseConfig.pad0RouletteExtractEnabled) add(s(R.string.pad0_brush_roulette))
                if (settings.autoSwitchGameByForeground) add(s(R.string.pad0_spec_auto))
            }.joinToString(" · ").ifEmpty { s(R.string.ov_card_none_set) }
            val skHelpTitle = if (isPadClassic) R.string.help_pad_classic_skills_title else R.string.help_pad0_skills_title
            val skHelpBody = if (isPadClassic) R.string.help_pad_classic_skills_body else R.string.help_pad0_skills_body
            addAccordionGroupCard(1, s(R.string.pad_quick_skills_roulette_title), p1Summary, autoCastOn || activePreset.baseConfig.pad0RouletteExtractEnabled, ACCENT_PURPLE, p, skHelpTitle, skHelpBody)?.let { pb ->
                val r1 = hRow(bottomMarginDp = 3)
                r1.addView(makeToggle(s(R.string.pad0_sw_auto_skill), autoCastOn, p, weight = 1f) {
                    onUpdateSettings {
                        if (isPadClassic) it.copy(padClassicSkillConfig = it.padClassicSkillConfig.copy(autoCastEnabled = !autoCastOn))
                        else it.copy(pad0SkillConfig = it.pad0SkillConfig.copy(autoCastEnabled = !autoCastOn))
                    }
                })
                r1.addView(makeToggle(s(R.string.pad0_sw_skill_confirm), autoConfirmOn, p, weight = 1f, marginEndDp = 0) {
                    onUpdateSettings {
                        if (isPadClassic) it.copy(padClassicSkillConfig = it.padClassicSkillConfig.copy(autoTapConfirmDialog = !autoConfirmOn))
                        else it.copy(pad0SkillConfig = it.pad0SkillConfig.copy(autoTapConfirmDialog = !autoConfirmOn))
                    }
                })
                pb.addView(r1)
                val r2 = hRow(bottomMarginDp = 3)
                r2.addView(makeToggle(s(R.string.pad0_sw_roulette_extract), activePreset.baseConfig.pad0RouletteExtractEnabled, p, weight = 1f) {
                    onUpdateActivePresetConfig {
                        if (isPadClassic) it.copy(padClassicMode = true, pad0Mode = false, pad0RouletteExtractEnabled = !it.pad0RouletteExtractEnabled)
                        else it.copy(pad0Mode = true, padClassicMode = false, pad0RouletteExtractEnabled = !it.pad0RouletteExtractEnabled)
                    }
                })
                r2.addView(makeToggle(s(R.string.game_auto_switch_title), settings.autoSwitchGameByForeground, p, weight = 1f, marginEndDp = 0) {
                    onUpdateSettings { it.copy(autoSwitchGameByForeground = !it.autoSwitchGameByForeground) }
                })
                pb.addView(r2)
                val padProfile = settings.activeGameProfile
                val padWave = settings.currentWaveFor(padProfile)
                val waveRow = hRow(bottomMarginDp = 0)
                waveRow.addView(TextView(context).apply {
                    text = s(R.string.pad_current_wave_fmt, padWave)
                    textSize = 9.5f
                    typeface = Typeface.DEFAULT_BOLD
                    setTextColor(p.onSurfaceVariant)
                    layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
                })
                waveRow.addView(makeChip("‹", padH = 8) {
                    onUpdateSettings { it.withCurrentWaveFor(padProfile, (it.currentWaveFor(padProfile) - 1).coerceIn(1, 20)) }
                }.also { styleChip(it, p.chipOffBg, p.onSurface, p.chipOffStroke) })
                waveRow.addView(makeChip("›", padH = 8, marginEndDp = 0) {
                    onUpdateSettings { it.withCurrentWaveFor(padProfile, (it.currentWaveFor(padProfile) + 1).coerceIn(1, 20)) }
                }.also { styleChip(it, p.chipOffBg, p.onSurface, p.chipOffStroke) })
                pb.addView(waveRow)
            }
        }

        // Card 1 (Purple, TOS only): Stage Wave Scripts (L1 Filter + 6/Page), Stepper & Bypassed Grey Skill Restore
        val curScript = activeStageScript
        val q1ScriptSummary = if (curScript != null) {
            "${curScript.stageName} · W$activeStageWaveIndex/${curScript.waves.size}"
        } else {
            s(R.string.stage_scripts_badge_fmt, savedStageScripts.size)
        }
        if (!isPadFamily) addAccordionGroupCard(1, s(R.string.ov_card_stage_scripts), q1ScriptSummary, curScript != null || bypassedGreySkills.isNotEmpty(), ACCENT_PURPLE, p, R.string.help_stage_scripts_title, R.string.help_stage_scripts_body)?.let { stBody ->
            if (curScript != null && curScript.waves.isNotEmpty()) {
                val totalW = curScript.waves.lastOrNull()?.waveIndex ?: curScript.waves.size
                val stepRow = hRow(bottomMarginDp = 4)
                stepRow.addView(TextView(context).apply {
                    text = s(R.string.stage_scripts_active_banner_fmt, curScript.stageName, activeStageWaveIndex, totalW)
                    textSize = 9.5f
                    typeface = Typeface.DEFAULT_BOLD
                    maxLines = 2
                    setTextColor(p.primary)
                    layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = dp(4) }
                })
                stepRow.addView(makeChip("‹", padH = 6) { onStepStageWave(-1) }.also { styleChip(it, p.chipOffBg, p.onSurface, p.chipOffStroke) })
                stepRow.addView(makeChip("›", padH = 6) { onStepStageWave(+1) }.also { styleChip(it, p.chipOffBg, p.onSurface, p.chipOffStroke) })
                stepRow.addView(makeChip("×", padH = 6, marginEndDp = 0) { onDeactivateStageScript() }.also { styleChip(it, p.errorContainer, p.onErrorContainer, null) })
                stBody.addView(stepRow)
            }

            if (bypassedGreySkills.isNotEmpty()) {
                stBody.addView(makeSubLabel(s(R.string.ov_bypassed_restore_hdr), p))
                val greyScroll = HorizontalScrollView(context).apply {
                    isHorizontalScrollBarEnabled = false
                    layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply { bottomMargin = dp(4) }
                }
                val greyRow = LinearLayout(context).apply { orientation = LinearLayout.HORIZONTAL }
                for (sk in bypassedGreySkills) {
                    val lbl = "⊘ ${sk.titleZhTw.ifBlank { sk.chips.joinToString { it.label } }}"
                    greyRow.addView(makeChip(lbl, padH = 6) { onRestoreBypassedSkill(sk) }.also {
                        styleChip(it, p.chipOffBg, p.onSurfaceVariant, p.outline)
                    })
                }
                greyScroll.addView(greyRow)
                stBody.addView(greyScroll)
            }

            if (savedStageScripts.isEmpty()) {
                stBody.addView(makeSubLabel(s(R.string.ov_stage_empty_hint), p))
            } else {
                // Level-1 Game Portal Filter Strip
                val l1Scroll = HorizontalScrollView(context).apply {
                    isHorizontalScrollBarEnabled = false
                    layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply { bottomMargin = dp(4) }
                }
                val l1Row = LinearLayout(context).apply { orientation = LinearLayout.HORIZONTAL }
                l1Row.addView(makeToggle("${s(R.string.stage_filter_all)}(${savedStageScripts.size})", stageL1Filter == "ALL", p) {
                    stageL1Filter = "ALL"; stagePickerPage = 0; rebuildContent(preserveScroll = false)
                })
                for (entry in StageHierarchyHelper.ENTRY_ORDER) {
                    val cnt = savedStageScripts.count { it.entryCategory.ifBlank { "大型活動" } == entry }
                    if (cnt > 0 || stageL1Filter == entry) {
                        l1Row.addView(makeToggle("$entry($cnt)", stageL1Filter == entry, p) {
                            stageL1Filter = entry; stagePickerPage = 0; rebuildContent(preserveScroll = false)
                        })
                    }
                }
                l1Scroll.addView(l1Row)
                stBody.addView(l1Scroll)

                val filteredScripts = if (stageL1Filter == "ALL") savedStageScripts
                else savedStageScripts.filter { it.entryCategory.ifBlank { "大型活動" } == stageL1Filter }

                val pageSize = 6
                val totalPages = ((filteredScripts.size + pageSize - 1) / pageSize).coerceAtLeast(1)
                stagePickerPage = stagePickerPage.coerceIn(0, totalPages - 1)
                val slice = filteredScripts.drop(stagePickerPage * pageSize).take(pageSize)
                for ((rowIdx, pair) in slice.chunked(2).withIndex()) {
                    val sRow = hRow(bottomMarginDp = if (totalPages > 1 || rowIdx < slice.chunked(2).lastIndex) 4 else 0)
                    pair.forEachIndexed { idx, sc ->
                        val isAct = curScript?.stageKey == sc.stageKey
                        sRow.addView(makeToggle("${sc.stageName} (${sc.waves.size})", isAct, p, weight = 1f, marginEndDp = if (idx == 1 || pair.size == 1) 0 else 4) {
                            if (isAct) onDeactivateStageScript() else onActivateStageScript(sc)
                        })
                    }
                    if (pair.size == 1) {
                        sRow.addView(View(context).apply { layoutParams = LinearLayout.LayoutParams(0, dp(1), 1f) })
                    }
                    stBody.addView(sRow)
                }
                if (totalPages > 1) {
                    val pgRow = hRow(bottomMarginDp = 0)
                    pgRow.addView(makeChip("‹", weight = 0.7f) {
                        stagePickerPage = (stagePickerPage - 1).coerceAtLeast(0)
                        rebuildContent(preserveScroll = false)
                    }.also { styleChip(it, p.chipOffBg, p.onSurface, p.chipOffStroke) })
                    pgRow.addView(TextView(context).apply {
                        text = "${s(R.string.ov_stage_page_fmt, stagePickerPage + 1, totalPages)} (${filteredScripts.size})"
                        textSize = 9.5f
                        typeface = Typeface.DEFAULT_BOLD
                        gravity = Gravity.CENTER
                        setTextColor(p.onSurfaceVariant)
                        layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.6f)
                    })
                    pgRow.addView(makeChip("›", weight = 0.7f, marginEndDp = 0) {
                        stagePickerPage = (stagePickerPage + 1).coerceAtMost(totalPages - 1)
                        rebuildContent(preserveScroll = false)
                    }.also { styleChip(it, p.chipOffBg, p.onSurface, p.chipOffStroke) })
                    stBody.addView(pgRow)
                }
            }
        }

        // Card 2 (Teal): Battle Assist Modes (TOS: Hold-Replan + Invert; P&D: Blind Board Mode + Invert)
        val invLabel = invertSummaryLabel()
        val pad0BlindMode = activePreset.baseConfig.pad0BlindBoardMode
        val tosHoldOn = !isPadFamily && settings.holdReplanEnabled
        val q2ModeSummary = buildList {
            if (isPadFamily && pad0BlindMode != Pad0BlindBoardMode.OFF) {
                add(LocaleHelper.pad0BlindBoardModeLabel(lctx, pad0BlindMode))
            }
            if (tosHoldOn) {
                val trig = s(if (settings.holdReplanNudge) R.string.mode_hold_trigger_nudge else R.string.mode_hold_trigger_inplace)
                add("${s(R.string.ov_hold)} · $trig")
            }
            if (invLabel != null) add(invLabel)
        }.joinToString(" · ").ifEmpty { s(R.string.ov_card_none_set) }
        val q2HelpTitle = when {
            isPadClassic -> R.string.help_pad_classic_quick_modes_title
            isPad0 -> R.string.help_pad0_quick_modes_title
            else -> R.string.help_modes_title
        }
        val q2HelpBody = when {
            isPadClassic -> R.string.help_pad_classic_quick_modes_body
            isPad0 -> R.string.help_pad0_quick_modes_body
            else -> R.string.help_modes_body
        }
        addAccordionGroupCard(2, s(R.string.section_modes), q2ModeSummary, tosHoldOn || invLabel != null || (isPadFamily && pad0BlindMode != Pad0BlindBoardMode.OFF), ACCENT_TEAL, p, q2HelpTitle, q2HelpBody)?.let { modeBody ->
            if (isPadFamily) {
                modeBody.addView(makeSubLabel(s(R.string.pad0_blind_mode_label), p))
                val qb1 = hRow(bottomMarginDp = 3)
                listOf(Pad0BlindBoardMode.OFF, Pad0BlindBoardMode.AUTO_SWEEP_AND_SOLVE).forEachIndexed { idx, mode ->
                    qb1.addView(makeToggle(LocaleHelper.pad0BlindBoardModeLabel(lctx, mode), pad0BlindMode == mode, p, weight = 1f, marginEndDp = if (idx == 1) 0 else 3) {
                        onUpdateActivePresetConfig {
                            if (isPadClassic) it.copy(padClassicMode = true, pad0Mode = false, pad0BlindBoardMode = mode)
                            else it.copy(pad0Mode = true, padClassicMode = false, pad0BlindBoardMode = mode)
                        }
                    })
                }
                modeBody.addView(qb1)
                val qb2 = hRow(bottomMarginDp = 4)
                listOf(Pad0BlindBoardMode.AUTO_SWEEP_ONLY, Pad0BlindBoardMode.FORCE_SWEEP_AND_SOLVE).forEachIndexed { idx, mode ->
                    qb2.addView(makeToggle(LocaleHelper.pad0BlindBoardModeLabel(lctx, mode), pad0BlindMode == mode, p, weight = 1f, marginEndDp = if (idx == 1) 0 else 3) {
                        onUpdateActivePresetConfig {
                            if (isPadClassic) it.copy(padClassicMode = true, pad0Mode = false, pad0BlindBoardMode = mode)
                            else it.copy(pad0Mode = true, padClassicMode = false, pad0BlindBoardMode = mode)
                        }
                    })
                }
                modeBody.addView(qb2)
                modeBody.addView(makeSubDivider(p))
            }
            populateHoldAndInvertControls(modeBody, p)
        }

        // Card 3 (Amber): Unified 6-Tier Swipe Speed Presets (Strictly Isolated per Game!)
        val activeStepMs = settings.stepDurationMsFor(settings.activeGameProfile)
        val activeSpeed = SwipeSpeedPreset.fromStepDurationMs(activeStepMs)
        val q3Summary = if (isPad0) {
            "${LocaleHelper.speedLabel(lctx, activeSpeed)} · ${activeStepMs}${s(R.string.unit_ms)} · ${LocaleHelper.pad0TouchModeLabel(lctx, settings.pad0TouchMode)}"
        } else {
            "${LocaleHelper.speedLabel(lctx, activeSpeed)} · ${activeStepMs}${s(R.string.unit_ms)}"
        }
        addAccordionGroupCard(3, s(R.string.section_speed), q3Summary, true, ACCENT_AMBER, p, R.string.help_speed_title, R.string.help_speed_body)?.let { spdBody ->
            populateSpeedPresetSection(spdBody, p)
        }
    }

    // ==================== TAB 1 (P&D 0 & Classic P&D): UNIFIED 6-CARD TOS-PARITY STRATEGY WORKBENCH ====================
    private fun buildPadStrategyTab(p: OverlayPalette, isClassic: Boolean) {
        val cfg = activePreset.baseConfig
        val profile = if (isClassic) GameProfile.PAD_CLASSIC else GameProfile.PAD0
        val goalLabel = LocaleHelper.goalSummary(lctx, cfg)
        val gameTitle = s(if (isClassic) R.string.game_profile_pad_classic else R.string.game_profile_pad0)

        fun updatePad(fn: (RuleConfig) -> RuleConfig) {
            onUpdateActivePresetConfig {
                fn(it).copy(padClassicMode = isClassic, pad0Mode = !isClassic)
            }
        }

        // ---------- Sticky Active Strategy Header Bar (mirrors TOS) ----------
        val topBg = if (p.isDark) Color.rgb(34, 30, 48) else Color.rgb(242, 236, 255)
        val topStroke = if (p.isDark) Color.argb(185, 148, 124, 224) else Color.argb(120, 123, 31, 162)
        val topTitleFg = if (p.isDark) Color.rgb(234, 226, 255) else Color.rgb(52, 24, 118)
        val topCard = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            background = roundedBg(topBg, dp(10).toFloat(), topStroke)
            setPadding(dp(8), dp(6), dp(8), dp(6))
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(8) }
        }
        val topBar = hRow(bottomMarginDp = 0)
        topBar.addView(TextView(context).apply {
            text = "$gameTitle · $goalLabel"
            textSize = 10.5f
            typeface = Typeface.DEFAULT_BOLD
            maxLines = 2
            setTextColor(topTitleFg)
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = dp(6) }
        })
        topBar.addView(makeChip(s(R.string.btn_reset_strategy), padH = 7, marginEndDp = 4) {
            expandedShapeElemIdx = null
            expandedCondElemIdx = null
            onResetStrategy()
        }.also { styleChip(it, p.chipOffBg, p.onSurface, p.outline) })
        topBar.addView(makeHelpCircleView(p, ACCENT_PURPLE) {
            onShowDrawerHelp?.invoke(
                s(if (isClassic) R.string.help_pad_classic_strategy_overview_title else R.string.help_pad0_strategy_overview_title),
                s(if (isClassic) R.string.help_pad_classic_strategy_overview_body else R.string.help_pad0_strategy_overview_body)
            )
        })
        topCard.addView(topBar)
        contentHost.addView(topCard)

        // ==================== CARD ① (Indigo): 目标与连击 ====================
        val styleSummary = if (isClassic) {
            LocaleHelper.padClassicDamageStyleLabel(lctx, cfg.padClassicDamageStyle)
        } else {
            LocaleHelper.pad0DamageStyleLabel(lctx, cfg.pad0DamageStyle)
        }
        val c0Summary = buildList {
            add(goalLabel)
            add(styleSummary)
            if (cfg.minTotalCombo > 0 && cfg.exactTotalCombo < 0) add("≥${cfg.minTotalCombo}C")
            if (cfg.exactTotalCombo >= 0) add("=${cfg.exactTotalCombo}C")
            if (cfg.maxTotalCombo >= 0) add("≤${cfg.maxTotalCombo}C")
            if (cfg.comboParity == ComboParity.ODD) add(s(R.string.combo_type_odd))
            if (cfg.comboParity == ComboParity.EVEN) add(s(R.string.combo_type_even))
            if (cfg.disableCascades) add(s(R.string.pad_sw_no_cascade))
        }.joinToString(" · ")
        addAccordionGroupCard(
            0,
            s(R.string.ov_card_goal_combo),
            c0Summary,
            true,
            ACCENT_INDIGO,
            p,
            if (isClassic) R.string.help_pad_classic_goal_title else R.string.help_pad0_goal_combo_title,
            if (isClassic) R.string.help_pad_classic_goal_body else R.string.help_pad0_goal_combo_body
        )?.let { body ->
            body.addView(makeSubLabel(s(R.string.section_goal_mode), p))
            val group = cfg.goalMode.normalizedGroup()
            val gRow1 = hRow(bottomMarginDp = 3)
            gRow1.addView(makeToggle(s(R.string.goal_group_high_combo), group == StrategyGoalMode.HIGH_COMBO, p, weight = 1f) {
                updatePad { it.copy(goalMode = StrategyGoalMode.HIGH_COMBO, minDistinctElements = 0) }
            })
            gRow1.addView(makeToggle(s(R.string.goal_group_n_balance), group == StrategyGoalMode.N_COLOR_BALANCE, p, weight = 1f) {
                updatePad {
                    val n = it.goalParamN.coerceIn(2, 5)
                    it.copy(goalMode = StrategyGoalMode.N_COLOR_BALANCE, goalParamN = n, minDistinctElements = n)
                }
            })
            gRow1.addView(makeToggle(s(R.string.goal_group_n_all), group == StrategyGoalMode.N_COLOR_ALL, p, weight = 1f, marginEndDp = 0) {
                updatePad {
                    val n = it.goalParamN.coerceIn(2, 6)
                    it.copy(goalMode = StrategyGoalMode.N_COLOR_ALL, goalParamN = n, minDistinctElements = n)
                }
            })
            body.addView(gRow1)

            val gRow2 = hRow(bottomMarginDp = 4)
            gRow2.addView(makeToggle(s(R.string.goal_group_single_x), group == StrategyGoalMode.SINGLE_COLOR_X_ORBS, p, weight = 1f) {
                updatePad { it.copy(goalMode = StrategyGoalMode.SINGLE_COLOR_X_ORBS, goalParamX = it.goalParamX.coerceIn(4, 9)) }
            })
            gRow2.addView(makeToggle(s(R.string.goal_group_multi_x), group == StrategyGoalMode.MULTI_COLOR_X_ORBS, p, weight = 1f, marginEndDp = 0) {
                updatePad {
                    val n = it.goalParamN.coerceIn(2, 5)
                    it.copy(goalMode = StrategyGoalMode.MULTI_COLOR_X_ORBS, goalParamN = n, goalParamX = it.goalParamX.coerceIn(4, 9), minDistinctElements = n)
                }
            })
            body.addView(gRow2)

            if (group == StrategyGoalMode.N_COLOR_BALANCE || group == StrategyGoalMode.N_COLOR_ALL || group == StrategyGoalMode.MULTI_COLOR_X_ORBS) {
                val nChoices = if (group == StrategyGoalMode.N_COLOR_ALL) listOf(2, 3, 4, 5, 6) else listOf(2, 3, 4, 5)
                val nRow = hRow(bottomMarginDp = 4)
                nChoices.forEachIndexed { idx, n ->
                    nRow.addView(makeToggle("${n}色", cfg.goalParamN == n, p, weight = 1f, marginEndDp = if (idx == nChoices.lastIndex) 0 else 3) {
                        updatePad {
                            it.copy(
                                goalParamN = n,
                                minDistinctElements = if (group != StrategyGoalMode.MULTI_COLOR_X_ORBS) n else it.minDistinctElements
                            )
                        }
                    })
                }
                body.addView(nRow)
            }

            if (group == StrategyGoalMode.SINGLE_COLOR_X_ORBS || group == StrategyGoalMode.MULTI_COLOR_X_ORBS) {
                val xRow = hRow(bottomMarginDp = 3)
                listOf(4, 5, 6, 7, 8, 9).forEachIndexed { idx, x ->
                    xRow.addView(makeToggle(s(R.string.goal_unit_orbs, x), cfg.goalParamX == x, p, weight = 1f, marginEndDp = if (idx == 5) 0 else 3) {
                        updatePad { it.copy(goalParamX = x) }
                    })
                }
                body.addView(xRow)
                if (group == StrategyGoalMode.SINGLE_COLOR_X_ORBS) {
                    val elRow = hRow(bottomMarginDp = 4)
                    elRow.addView(makeToggle(s(R.string.puzzle_elem_any), cfg.goalTargetElement !in 0..5, p, weight = 1.45f, marginEndDp = 3) {
                        updatePad { it.copy(goalTargetElement = -1) }
                    })
                    for (e in 0..5) {
                        elRow.addView(makeElementBtn(e, cfg.goalTargetElement == e, p, weight = 1f, marginEndDp = if (e == 5) 0 else 2) {
                            updatePad { it.copy(goalTargetElement = e) }
                        })
                    }
                    body.addView(elRow)
                }
            }

            // Damage Focus Style
            body.addView(makeSubDivider(p))
            body.addView(makeSubLabel(s(if (isClassic) R.string.pad_classic_damage_style_label else R.string.pad0_damage_style_label), p))
            if (isClassic) {
                val sr1 = hRow(bottomMarginDp = 3)
                listOf(PadClassicDamageStyle.COMBO_FIRST, PadClassicDamageStyle.TPA_4_COMBO, PadClassicDamageStyle.ROW_6_COMBO).forEachIndexed { idx, st ->
                    sr1.addView(makeToggle(LocaleHelper.padClassicDamageStyleLabel(lctx, st), cfg.padClassicDamageStyle == st, p, weight = 1f, marginEndDp = if (idx == 2) 0 else 3) {
                        updatePad { it.copy(padClassicDamageStyle = st) }
                    })
                }
                body.addView(sr1)
                val sr2 = hRow(bottomMarginDp = 4)
                listOf(PadClassicDamageStyle.CONNECT_12_COMBO, PadClassicDamageStyle.VDP_3X3_COMBO, PadClassicDamageStyle.T_SHAPE_5_COMBO, PadClassicDamageStyle.L_SHAPE_5_COMBO).forEachIndexed { idx, st ->
                    sr2.addView(makeToggle(LocaleHelper.padClassicDamageStyleLabel(lctx, st), cfg.padClassicDamageStyle == st, p, weight = 1f, marginEndDp = if (idx == 3) 0 else 3) {
                        updatePad { it.copy(padClassicDamageStyle = st) }
                    })
                }
                body.addView(sr2)
            } else {
                val sr1 = hRow(bottomMarginDp = 3)
                listOf(Pad0DamageStyle.COMBO_FIRST, Pad0DamageStyle.TPA_4_COMBO, Pad0DamageStyle.MASS_5_COMBO).forEachIndexed { idx, st ->
                    sr1.addView(makeToggle(LocaleHelper.pad0DamageStyleLabel(lctx, st), cfg.pad0DamageStyle == st, p, weight = 1f, marginEndDp = if (idx == 2) 0 else 3) {
                        updatePad { it.copy(pad0DamageStyle = st) }
                    })
                }
                body.addView(sr1)
                val sr2 = hRow(bottomMarginDp = 4)
                listOf(Pad0DamageStyle.CONNECT_6_COMBO, Pad0DamageStyle.CONNECT_8_COMBO).forEachIndexed { idx, st ->
                    sr2.addView(makeToggle(LocaleHelper.pad0DamageStyleLabel(lctx, st), cfg.pad0DamageStyle == st, p, weight = 1f, marginEndDp = if (idx == 1) 0 else 3) {
                        updatePad { it.copy(pad0DamageStyle = st) }
                    })
                }
                body.addView(sr2)
            }

            // Combo Constraints & Damage Control (Full TOS parity!)
            body.addView(makeSubDivider(p))
            body.addView(makeSubLabel(s(R.string.pad_combo_constraints_label), p))
            val minRow = hRow(bottomMarginDp = 3)
            listOf(0 to s(R.string.pad0_combo_any), 7 to "≥7C", 10 to "≥10C", 12 to "≥12C").forEachIndexed { idx, (c, lbl) ->
                minRow.addView(makeToggle(lbl, cfg.minTotalCombo == c && cfg.exactTotalCombo < 0, p, weight = 1f, marginEndDp = if (idx == 3) 0 else 3) {
                    updatePad {
                        val adjMax = if (c > 0 && it.maxTotalCombo in 0 until c) -1 else it.maxTotalCombo
                        it.copy(minTotalCombo = c, exactTotalCombo = -1, maxTotalCombo = adjMax)
                    }
                })
            }
            body.addView(minRow)
            if (cfg.minTotalCombo > 0 && cfg.exactTotalCombo < 0) {
                body.addView(makeStepperRow("${s(R.string.pad_min_combo_label)} ≥${cfg.minTotalCombo}C", p, {
                    updatePad { it.copy(minTotalCombo = (it.minTotalCombo - 1).coerceIn(0, 16)) }
                }, {
                    updatePad {
                        val nxt = (it.minTotalCombo + 1).coerceIn(1, 16)
                        val adjMax = if (it.maxTotalCombo in 0 until nxt) -1 else it.maxTotalCombo
                        it.copy(minTotalCombo = nxt, maxTotalCombo = adjMax)
                    }
                }))
            }

            val advComboRow = hRow(bottomMarginDp = 3)
            val isExactPos = cfg.exactTotalCombo > 0
            advComboRow.addView(makeToggle(if (isExactPos) "=${cfg.exactTotalCombo}C" else s(R.string.pad_exact_combo_label), isExactPos, p, weight = 1.1f) {
                updatePad {
                    if (it.exactTotalCombo > 0) it.copy(exactTotalCombo = -1)
                    else it.copy(exactTotalCombo = 6, minTotalCombo = 0, maxTotalCombo = -1)
                }
            })
            advComboRow.addView(makeToggle(s(R.string.combo_type_odd), cfg.comboParity == ComboParity.ODD, p, weight = 1f) {
                updatePad { it.copy(comboParity = if (it.comboParity == ComboParity.ODD) ComboParity.ANY else ComboParity.ODD, exactTotalCombo = -1) }
            })
            advComboRow.addView(makeToggle(s(R.string.combo_type_even), cfg.comboParity == ComboParity.EVEN, p, weight = 1f) {
                updatePad { it.copy(comboParity = if (it.comboParity == ComboParity.EVEN) ComboParity.ANY else ComboParity.EVEN, exactTotalCombo = -1) }
            })
            advComboRow.addView(makeToggle(s(R.string.combo_type_zero), cfg.exactTotalCombo == 0, p, weight = 1.1f, marginEndDp = 0) {
                updatePad {
                    if (it.exactTotalCombo == 0) it.copy(exactTotalCombo = -1)
                    else it.copy(exactTotalCombo = 0, minTotalCombo = 0, maxTotalCombo = -1, comboParity = ComboParity.ANY)
                }
            })
            body.addView(advComboRow)
            if (isExactPos) {
                body.addView(makeStepperRow("${s(R.string.pad_exact_combo_label)} =${cfg.exactTotalCombo}C", p, {
                    updatePad { it.copy(exactTotalCombo = (it.exactTotalCombo - 1).coerceIn(1, 15)) }
                }, {
                    updatePad { it.copy(exactTotalCombo = (it.exactTotalCombo + 1).coerceIn(1, 15)) }
                }))
            }

            body.addView(makeSubLabel(s(R.string.pad_classic_max_combo_label), p))
            val capRow = hRow(bottomMarginDp = if (cfg.maxTotalCombo >= 0) 3 else 0)
            listOf(-1 to s(R.string.pad0_combo_any), 5 to "≤5C", 7 to "≤7C", 9 to "≤9C").forEach { (mc, lbl) ->
                capRow.addView(makeToggle(lbl, cfg.maxTotalCombo == mc, p, weight = 1f, marginEndDp = 3) {
                    updatePad {
                        val adjMin = if (mc >= 0 && it.minTotalCombo > mc) 0 else it.minTotalCombo
                        it.copy(
                            maxTotalCombo = mc,
                            minTotalCombo = adjMin,
                            exactTotalCombo = if (mc >= 0) -1 else it.exactTotalCombo
                        )
                    }
                })
            }
            capRow.addView(makeToggle(s(R.string.pad_sw_no_cascade), cfg.disableCascades, p, weight = 1.15f, marginEndDp = 0) {
                updatePad { it.copy(disableCascades = !it.disableCascades) }
            })
            body.addView(capRow)
            if (cfg.maxTotalCombo >= 0) {
                body.addView(makeStepperRow("${s(R.string.pad_max_combo_label)} ≤${cfg.maxTotalCombo}C", p, {
                    updatePad {
                        val nxt = (it.maxTotalCombo - 1).coerceIn(1, 15)
                        val adjMin = if (it.minTotalCombo > nxt) 0 else it.minTotalCombo
                        it.copy(maxTotalCombo = nxt, minTotalCombo = adjMin)
                    }
                }, {
                    updatePad { it.copy(maxTotalCombo = (it.maxTotalCombo + 1).coerceIn(1, 15)) }
                }))
            }
        }

        // ==================== CARD ② (Teal): 属性与珠数 ====================
        val customMatrixCnt = (0..5).count { e -> cfg.elementRules.getOrElse(e) { ElementRule() } != ElementRule() }
        val reqFirstCnt = Integer.bitCount(cfg.requiredFirstWaveElementsMask and 0x3F)
        val unmatchCnt = Integer.bitCount(cfg.unmatchableElementsMask and 0x3F)
        val c1Summary = buildList {
            if (cfg.minDistinctElements > 0) add("≥${cfg.minDistinctElements}色")
            if (reqFirstCnt > 0) add("首消×$reqFirstCnt")
            if (unmatchCnt > 0) add("禁珠×$unmatchCnt")
            if (customMatrixCnt > 0) add("矩阵×$customMatrixCnt")
        }.joinToString(" · ").ifEmpty { s(R.string.ov_card_none_set) }
        addAccordionGroupCard(
            1,
            s(R.string.ov_card_elem_count),
            c1Summary,
            c1Summary != s(R.string.ov_card_none_set),
            ACCENT_TEAL,
            p,
            if (isClassic) R.string.help_pad_classic_elem_matrix_title else R.string.help_pad0_elem_matrix_title,
            if (isClassic) R.string.help_pad_classic_elem_matrix_body else R.string.help_pad0_elem_matrix_body
        )?.let { body ->
            body.addView(makeSubLabel(s(R.string.elem_min_distinct_label), p))
            val dRow = hRow(bottomMarginDp = 4)
            listOf(0, 2, 3, 4, 5, 6).forEachIndexed { idx, n ->
                val lbl = if (n == 0) s(R.string.elem_min_distinct_any) else "≥${n}色"
                dRow.addView(makeToggle(lbl, cfg.minDistinctElements == n, p, weight = 1f, marginEndDp = if (idx == 5) 0 else 3) {
                    updatePad { it.copy(minDistinctElements = n) }
                })
            }
            body.addView(dRow)

            body.addView(makeSubLabel(s(R.string.pad_elem_req_first_label), p))
            val rfRow = hRow(bottomMarginDp = 4)
            for (e in 0..5) {
                val bit = 1 shl e
                val on = (cfg.requiredFirstWaveElementsMask and bit) != 0
                rfRow.addView(makeElementBtn(e, on, p, weight = 1f, marginEndDp = if (e == 5) 0 else 3) {
                    updatePad {
                        val nextMask = it.requiredFirstWaveElementsMask xor bit
                        val nextUnm = if ((nextMask and bit) != 0) it.unmatchableElementsMask and bit.inv() else it.unmatchableElementsMask
                        it.copy(requiredFirstWaveElementsMask = nextMask, unmatchableElementsMask = nextUnm)
                    }
                })
            }
            body.addView(rfRow)

            body.addView(makeSubLabel(s(R.string.pad0_unmatchable_label), p))
            val uRow = hRow(bottomMarginDp = 4)
            for (e in 0..5) {
                val bit = 1 shl e
                val on = (cfg.unmatchableElementsMask and bit) != 0
                uRow.addView(makeElementBtn(e, on, p, weight = 1f, marginEndDp = if (e == 5) 0 else 3) {
                    updatePad {
                        val nextUnm = it.unmatchableElementsMask xor bit
                        val nextReq = if ((nextUnm and bit) != 0) it.requiredFirstWaveElementsMask and bit.inv() else it.requiredFirstWaveElementsMask
                        it.copy(unmatchableElementsMask = nextUnm, requiredFirstWaveElementsMask = nextReq)
                    }
                })
            }
            body.addView(uRow)

            // Full TOS-parity 5-column Single-Color Rule Matrix (Shape incl. 全消/首次全消 | Priority 4-state | Timing incl. 禁消 | Cond▾ | 全矩阵重置)
            addPadElementRuleMatrix(
                body = body,
                cfg = cfg,
                p = p,
                onUpdate = { fn -> updatePad(fn) }
            )
        }

        // ==================== CARD ③ (Amber): 觉醒与形态 ====================
        val c2Summary = buildList {
            if (cfg.shapeShield.requireSquare3x3Count > 0) add("3×3")
            if (isClassic && cfg.padClassicRequireHeartL) add(s(R.string.pad_classic_sw_heart_l))
            if (cfg.pad0RequireHeartColumnFua) add(s(R.string.pad0_sw_heart_fua))
            if (cfg.pad0RequireHeart3x3Sfua) add(s(R.string.pad0_sw_heart_sfua))
            if (isClassic && cfg.shapeShield.requireTCount > 0) add(s(R.string.shape_t))
            if (cfg.shapeShield.requireLCount > 0) add(s(R.string.shape_l))
            if (cfg.crossShield.requiredCount > 0) add(s(R.string.shape_cross))
            if (cfg.pad0PreferLUnlock) add(s(R.string.pad0_sw_l_unlock))
        }.joinToString(" · ").ifEmpty { s(R.string.ov_card_none_set) }
        addAccordionGroupCard(
            2,
            s(R.string.pad_card_awakening_shape),
            c2Summary,
            c2Summary != s(R.string.ov_card_none_set),
            ACCENT_AMBER,
            p,
            if (isClassic) R.string.help_pad_classic_awakening_title else R.string.help_pad0_awakening_title,
            if (isClassic) R.string.help_pad_classic_awakening_body else R.string.help_pad0_awakening_body
        )?.let { body ->
            val r1 = hRow(bottomMarginDp = 3)
            r1.addView(makeToggle(s(R.string.shape_sq3x3), cfg.shapeShield.requireSquare3x3Count > 0, p, weight = 1f) {
                updatePad { it.copy(shapeShield = it.shapeShield.copy(requireSquare3x3Count = if (it.shapeShield.requireSquare3x3Count > 0) 0 else 1)) }
            })
            r1.addView(makeToggle(s(R.string.pad0_sw_heart_fua), cfg.pad0RequireHeartColumnFua, p, weight = 1f) {
                updatePad { it.copy(pad0RequireHeartColumnFua = !it.pad0RequireHeartColumnFua) }
            })
            r1.addView(makeToggle(s(R.string.pad0_sw_heart_sfua), cfg.pad0RequireHeart3x3Sfua, p, weight = 1f, marginEndDp = 0) {
                updatePad { it.copy(pad0RequireHeart3x3Sfua = !it.pad0RequireHeart3x3Sfua) }
            })
            body.addView(r1)

            val r2 = hRow(bottomMarginDp = if (isClassic) 3 else 0)
            r2.addView(makeToggle(s(R.string.shape_l), cfg.shapeShield.requireLCount > 0, p, weight = 1f) {
                updatePad { it.copy(shapeShield = it.shapeShield.copy(requireLCount = if (it.shapeShield.requireLCount > 0) 0 else 1)) }
            })
            r2.addView(makeToggle(s(R.string.shape_cross), cfg.crossShield.requiredCount > 0, p, weight = 1f) {
                updatePad { it.copy(crossShield = it.crossShield.copy(requiredCount = if (it.crossShield.requiredCount > 0) 0 else 1)) }
            })
            r2.addView(makeToggle(s(R.string.pad0_sw_l_unlock), cfg.pad0PreferLUnlock, p, weight = 1f, marginEndDp = 0) {
                updatePad { it.copy(pad0PreferLUnlock = !it.pad0PreferLUnlock) }
            })
            body.addView(r2)

            if (isClassic) {
                val r3 = hRow(bottomMarginDp = 3)
                r3.addView(makeToggle(s(R.string.pad_classic_sw_heart_l), cfg.padClassicRequireHeartL, p, weight = 1f) {
                    updatePad { it.copy(padClassicRequireHeartL = !it.padClassicRequireHeartL) }
                })
                r3.addView(makeToggle(s(R.string.shape_t), cfg.shapeShield.requireTCount > 0, p, weight = 1f) {
                    updatePad { it.copy(shapeShield = it.shapeShield.copy(requireTCount = if (it.shapeShield.requireTCount > 0) 0 else 1)) }
                })
                r3.addView(makeToggle(s(R.string.pad_classic_sw_cross_superblind), cfg.padClassicCrossClearSuperBlind, p, weight = 1f, marginEndDp = 0) {
                    updatePad { it.copy(padClassicCrossClearSuperBlind = !it.padClassicCrossClearSuperBlind) }
                })
                body.addView(r3)

                val r4 = hRow(bottomMarginDp = 0)
                r4.addView(makeToggle(s(R.string.pad_classic_sw_prioritize_nail), cfg.padClassicPrioritizeNail, p, weight = 1f, marginEndDp = 0) {
                    updatePad { it.copy(padClassicPrioritizeNail = !it.padClassicPrioritizeNail) }
                })
                body.addView(r4)
            }
        }

        // ==================== CARD ④ (Crimson): 机关与妨碍 ====================
        val c3Summary = buildList {
            if (cfg.pad0BlindBoardMode != Pad0BlindBoardMode.OFF) add(LocaleHelper.pad0BlindBoardModeLabel(lctx, cfg.pad0BlindBoardMode))
            if (isClassic && cfg.padClassicAutoFixedStart) add(s(R.string.pad_classic_sw_auto_fixed_start))
            if (cfg.pad0MustClearBombs) add(s(R.string.pad0_orb_bomb))
            if (cfg.pad0AvoidPoison) add(s(R.string.pad0_sw_avoid_poison))
            if (cfg.pad0RouletteExtractEnabled) add(s(R.string.pad0_brush_roulette))
        }.joinToString(" · ").ifEmpty { s(R.string.ov_card_none_set) }
        addAccordionGroupCard(
            3,
            s(R.string.pad_card_hazards_gimmicks),
            c3Summary,
            true,
            ACCENT_CRIMSON,
            p,
            if (isClassic) R.string.help_pad_classic_hazards_title else R.string.help_pad0_hazards_title,
            if (isClassic) R.string.help_pad_classic_hazards_body else R.string.help_pad0_hazards_body
        )?.let { body ->
            body.addView(makeSubLabel(s(R.string.pad0_blind_mode_label), p))
            val bRow1 = hRow(bottomMarginDp = 3)
            listOf(Pad0BlindBoardMode.OFF, Pad0BlindBoardMode.AUTO_SWEEP_AND_SOLVE).forEachIndexed { idx, mode ->
                bRow1.addView(makeToggle(LocaleHelper.pad0BlindBoardModeLabel(lctx, mode), cfg.pad0BlindBoardMode == mode, p, weight = 1f, marginEndDp = if (idx == 1) 0 else 3) {
                    updatePad { it.copy(pad0BlindBoardMode = mode) }
                })
            }
            body.addView(bRow1)
            val bRow2 = hRow(bottomMarginDp = 4)
            listOf(Pad0BlindBoardMode.AUTO_SWEEP_ONLY, Pad0BlindBoardMode.FORCE_SWEEP_AND_SOLVE).forEachIndexed { idx, mode ->
                bRow2.addView(makeToggle(LocaleHelper.pad0BlindBoardModeLabel(lctx, mode), cfg.pad0BlindBoardMode == mode, p, weight = 1f, marginEndDp = if (idx == 1) 0 else 3) {
                    updatePad { it.copy(pad0BlindBoardMode = mode) }
                })
            }
            body.addView(bRow2)

            if (isClassic) {
                val fsRow = hRow(bottomMarginDp = 4)
                fsRow.addView(makeToggle(s(R.string.pad_classic_sw_auto_fixed_start), cfg.padClassicAutoFixedStart, p, weight = 1f, marginEndDp = 0) {
                    updatePad { it.copy(padClassicAutoFixedStart = !it.padClassicAutoFixedStart) }
                })
                body.addView(fsRow)
            }
            body.addView(makeSubDivider(p))

            val h1 = hRow(bottomMarginDp = 3)
            h1.addView(makeToggle(s(R.string.pad0_sw_must_clear_bombs), cfg.pad0MustClearBombs, p, weight = 1f) {
                updatePad { it.copy(pad0MustClearBombs = !it.pad0MustClearBombs) }
            })
            h1.addView(makeToggle(s(R.string.pad0_sw_avoid_poison), cfg.pad0AvoidPoison, p, weight = 1f) {
                updatePad { it.copy(pad0AvoidPoison = !it.pad0AvoidPoison) }
            })
            h1.addView(makeToggle(s(R.string.pad0_sw_avoid_mortal_poison), cfg.pad0AvoidMortalPoison, p, weight = 1f, marginEndDp = 0) {
                updatePad { it.copy(pad0AvoidMortalPoison = !it.pad0AvoidMortalPoison) }
            })
            body.addView(h1)

            body.addView(makeSubLabel(s(R.string.pad0_jammer_policy_label), p))
            val jRow = hRow(bottomMarginDp = 4)
            listOf(0 to R.string.pad0_jammer_ignore, 1 to R.string.pad0_jammer_soft, 2 to R.string.pad0_jammer_hard).forEachIndexed { idx, (pol, res) ->
                jRow.addView(makeToggle(s(res), cfg.pad0JammerPolicy == pol, p, weight = 1f, marginEndDp = if (idx == 2) 0 else 3) {
                    updatePad { it.copy(pad0JammerPolicy = pol) }
                })
            }
            body.addView(jRow)
            body.addView(makeSubDivider(p))

            val rRow = hRow(bottomMarginDp = if (cfg.pad0RouletteExtractEnabled) 3 else 0)
            rRow.addView(makeToggle(s(R.string.pad0_sw_avoid_roulette), cfg.pad0AvoidRouletteMatches, p, weight = 1f) {
                updatePad { it.copy(pad0AvoidRouletteMatches = !it.pad0AvoidRouletteMatches) }
            })
            rRow.addView(makeToggle(s(R.string.pad0_sw_roulette_extract), cfg.pad0RouletteExtractEnabled, p, weight = 1f, marginEndDp = 0) {
                updatePad { it.copy(pad0RouletteExtractEnabled = !it.pad0RouletteExtractEnabled) }
            })
            body.addView(rRow)

            if (cfg.pad0RouletteExtractEnabled) {
                val rCntRow = hRow(bottomMarginDp = 0)
                rCntRow.addView(TextView(context).apply {
                    text = s(R.string.pad0_roulette_max_fmt, cfg.pad0MaxRouletteExtracts)
                    textSize = 9.5f
                    typeface = Typeface.DEFAULT_BOLD
                    setTextColor(p.onSurfaceVariant)
                    layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.4f)
                })
                listOf(1, 2, 3).forEachIndexed { idx, cnt ->
                    rCntRow.addView(makeToggle("${cnt}颗", cfg.pad0MaxRouletteExtracts == cnt, p, weight = 0.7f, marginEndDp = if (idx == 2) 0 else 3) {
                        updatePad { it.copy(pad0MaxRouletteExtracts = cnt) }
                    })
                }
                body.addView(rCntRow)
            }
        }

        // ==================== CARD ⑤ (Blue): 预算与起手 (100% TOS Parity, Strictly Per-Game!) ====================
        val sysSteps = settings.maxStepsFor(profile)
        val sysBeam = settings.beamWidthFor(profile)
        val effSteps = if (cfg.useSystemSteps) sysSteps else cfg.maxSteps
        val effBeam = if (cfg.useSystemBeam) sysBeam else cfg.beamWidth
        val c4Summary = buildList {
            add("$effSteps${s(R.string.unit_steps)}")
            add(s(R.string.tag_beam_fmt, effBeam))
            if (!cfg.useSystemDiagonal) add(s(if (cfg.allowDiagonalMove) R.string.diag_force_on else R.string.diag_force_off))
            if (cfg.startPreset != StartPointPreset.ANY) add(s(if (cfg.startPreset == StartPointPreset.BOTTOM_LEFT) R.string.start_bl else R.string.start_br))
        }.joinToString(" · ")
        val c4Highlight = !cfg.useSystemSteps || !cfg.useSystemBeam || !cfg.useSystemDiagonal || cfg.startPreset != StartPointPreset.ANY
        addAccordionGroupCard(
            4,
            s(R.string.ov_card_budget_start),
            c4Summary,
            c4Highlight,
            ACCENT_BLUE,
            p,
            if (isClassic) R.string.help_pad_classic_budget_start_title else R.string.help_pad0_budget_start_title,
            if (isClassic) R.string.help_pad_classic_budget_start_body else R.string.help_pad0_budget_start_body
        )?.let { body ->
            val stepsHdrRow = hRow(bottomMarginDp = 3)
            stepsHdrRow.addView(TextView(context).apply {
                text = "${s(R.string.unit_steps)}: $effSteps"
                textSize = 10f
                typeface = Typeface.DEFAULT_BOLD
                setTextColor(p.primary)
                layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
            })
            stepsHdrRow.addView(makeToggle(s(if (cfg.useSystemSteps) R.string.budget_follow_system else R.string.budget_override_strategy), cfg.useSystemSteps, p, marginEndDp = 0) {
                updatePad { it.copy(useSystemSteps = !it.useSystemSteps, maxSteps = if (it.useSystemSteps) sysSteps else it.maxSteps) }
            })
            body.addView(stepsHdrRow)

            val stepChoices = if (isClassic) listOf(35, 50, 60, 80, 100, 120) else listOf(30, 45, 52, 65, 80, 100)
            val stepsRow = hRow(bottomMarginDp = 4)
            stepChoices.forEachIndexed { idx, st ->
                stepsRow.addView(makeToggle("$st", !cfg.useSystemSteps && cfg.maxSteps == st, p, weight = 1f, marginEndDp = if (idx == stepChoices.lastIndex) 0 else 3) {
                    updatePad { it.copy(maxSteps = st, useSystemSteps = false) }
                })
            }
            body.addView(stepsRow)

            body.addView(makeSubDivider(p))
            val beamHdrRow = hRow(bottomMarginDp = 2)
            val beamLabel = TextView(context).apply {
                text = "${s(R.string.slider_beam)}: $effBeam"
                textSize = 10f
                typeface = Typeface.DEFAULT_BOLD
                setTextColor(p.primary)
                layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
            }
            beamHdrRow.addView(beamLabel)
            beamHdrRow.addView(makeToggle(s(if (cfg.useSystemBeam) R.string.budget_follow_system else R.string.budget_override_strategy), cfg.useSystemBeam, p, marginEndDp = 0) {
                updatePad { it.copy(useSystemBeam = !it.useSystemBeam, beamWidth = if (it.useSystemBeam) sysBeam else it.beamWidth) }
            })
            body.addView(beamHdrRow)
            body.addView(makeComputeSeekBar(effBeam, p, beamLabel) { newBeam ->
                updatePad { it.copy(beamWidth = newBeam, useSystemBeam = false) }
            })

            body.addView(makeSubLabel(s(R.string.diag_move_strategy_label), p))
            val dRow = hRow(bottomMarginDp = 4)
            dRow.addView(makeToggle(s(R.string.diag_follow_system), cfg.useSystemDiagonal, p, weight = 1f) {
                updatePad { it.copy(useSystemDiagonal = true) }
            })
            dRow.addView(makeToggle(s(R.string.diag_force_on), !cfg.useSystemDiagonal && cfg.allowDiagonalMove, p, weight = 1f) {
                updatePad { it.copy(useSystemDiagonal = false, allowDiagonalMove = true) }
            })
            dRow.addView(makeToggle(s(R.string.diag_force_off), !cfg.useSystemDiagonal && !cfg.allowDiagonalMove, p, weight = 1f, marginEndDp = 0) {
                updatePad { it.copy(useSystemDiagonal = false, allowDiagonalMove = false) }
            })
            body.addView(dRow)

            body.addView(makeSubDivider(p))
            body.addView(makeSubLabel(s(R.string.section_start_char), p))
            val stRow = hRow(bottomMarginDp = 0)
            listOf(StartPointPreset.ANY to R.string.start_any, StartPointPreset.BOTTOM_LEFT to R.string.start_bl, StartPointPreset.BOTTOM_RIGHT to R.string.start_br).forEachIndexed { idx, (sp, res) ->
                stRow.addView(makeToggle(s(res), cfg.startPreset == sp, p, weight = 1f, marginEndDp = if (idx == 2) 0 else 3) {
                    updatePad { it.copy(startPreset = sp) }
                })
            }
            body.addView(stRow)
        }

        // ==================== CARD ⑥ (Purple): 预设与棋盘 (mirrors TOS 队长与特性!) ====================
        val activeSpec = if (isClassic) settings.padClassicBoardSpec else settings.pad0BoardSpec
        val specLabel = when (activeSpec) {
            Pad0BoardSpec.AUTO -> s(R.string.pad0_spec_auto)
            Pad0BoardSpec.GRID_6X5 -> s(R.string.pad0_spec_6x5)
            Pad0BoardSpec.GRID_7X6 -> s(R.string.pad0_spec_7x6)
            Pad0BoardSpec.GRID_5X4 -> s(R.string.pad0_spec_5x4)
        }
        val c5Summary = buildList {
            add(specLabel)
            add(LocaleHelper.displayPresetName(lctx, activePreset, isBuiltIn = true))
            if (cfg.forceSplitThree) add(s(R.string.tag_split_three))
            if (cfg.firstWaveOnlyScoring) add(s(R.string.tag_first_only))
        }.joinToString(" · ")
        addAccordionGroupCard(
            5,
            s(R.string.pad_card_preset_traits),
            c5Summary,
            cfg.forceSplitThree || cfg.firstWaveOnlyScoring || cfg.fourPlusPolicy != FourPlusPolicy.MAX_COMBO,
            ACCENT_PURPLE,
            p,
            if (isClassic) R.string.help_pad_classic_preset_traits_title else R.string.help_pad0_preset_traits_title,
            if (isClassic) R.string.help_pad_classic_preset_traits_body else R.string.help_pad0_preset_traits_body
        )?.let { body ->
            body.addView(makeSubLabel(s(R.string.pad0_board_spec_label), p))
            val specRow = hRow(bottomMarginDp = 4)
            listOf(
                Pad0BoardSpec.AUTO to R.string.pad0_spec_auto,
                Pad0BoardSpec.GRID_6X5 to R.string.pad0_spec_6x5,
                Pad0BoardSpec.GRID_7X6 to R.string.pad0_spec_7x6,
                Pad0BoardSpec.GRID_5X4 to R.string.pad0_spec_5x4
            ).forEachIndexed { idx, (sp, res) ->
                specRow.addView(makeToggle(s(res), activeSpec == sp, p, weight = 1f, marginEndDp = if (idx == 3) 0 else 3) {
                    onUpdateSettings {
                        if (isClassic) it.copy(padClassicBoardSpec = sp) else it.copy(pad0BoardSpec = sp)
                    }
                })
            }
            body.addView(specRow)

            body.addView(makeSubDivider(p))
            body.addView(makeSubLabel(s(R.string.pad_presets_label), p))
            val builtIns = TeamPresetRepository.defaultBuiltInPresetsForGame(profile)
            builtIns.chunked(2).forEachIndexed { rIdx, pair ->
                val pRow = hRow(bottomMarginDp = if (rIdx == builtIns.chunked(2).lastIndex) 4 else 3)
                pair.forEachIndexed { cIdx, pr ->
                    val lbl = LocaleHelper.displayPresetName(lctx, pr, isBuiltIn = true)
                    pRow.addView(makeToggle(lbl, activePreset.id == pr.id, p, weight = 1f, marginEndDp = if (cIdx == pair.lastIndex) 0 else 3) {
                        onUpdateSettings { it.withActivePresetIdFor(profile, pr.id) }
                    })
                }
                if (pair.size == 1) {
                    pRow.addView(View(context).apply { layoutParams = LinearLayout.LayoutParams(0, dp(1), 1f) })
                }
                body.addView(pRow)
            }

            body.addView(makeSubDivider(p))
            body.addView(makeSubLabel(s(R.string.pad_traits_label), p))
            val tRow = hRow(bottomMarginDp = 3)
            tRow.addView(makeToggle(s(R.string.pad_sw_split_three), cfg.forceSplitThree, p, weight = 1f) {
                updatePad { it.copy(forceSplitThree = !it.forceSplitThree) }
            })
            tRow.addView(makeToggle(s(R.string.pad_sw_first_wave_only), cfg.firstWaveOnlyScoring, p, weight = 1f, marginEndDp = 0) {
                updatePad { it.copy(firstWaveOnlyScoring = !it.firstWaveOnlyScoring) }
            })
            body.addView(tRow)

            val fpRow = hRow(bottomMarginDp = 0)
            listOf(
                FourPlusPolicy.MAX_COMBO to R.string.pad_four_plus_combo,
                FourPlusPolicy.MAX_ORBS to R.string.pad_four_plus_orbs,
                FourPlusPolicy.SINGLE_GROUP to R.string.pad_four_plus_single
            ).forEachIndexed { idx, (fp, res) ->
                fpRow.addView(makeToggle(s(res), cfg.fourPlusPolicy == fp, p, weight = 1f, marginEndDp = if (idx == 2) 0 else 3) {
                    updatePad { it.copy(fourPlusPolicy = fp) }
                })
            }
            body.addView(fpRow)
        }
    }

    /**
     * Full TOS-parity 5-column Single-Color Rule Matrix shared by Classic P&D and P&D 0:
     *   属性 | 形态 (19 choices incl. 全消 & 首次全消) | 优先 (正常/优先/留底≥1/保留) | 时机 (任意/首消/叠珠/禁消) | 条件▾ (最低消/珠数条件/首消组数/首次全消/强化+)
     */
    private fun addPadElementRuleMatrix(
        body: LinearLayout,
        cfg: RuleConfig,
        p: OverlayPalette,
        onUpdate: ((RuleConfig) -> RuleConfig) -> Unit
    ) {
        body.addView(makeSubDivider(p))
        val customMatrixCnt = (0..5).count { e ->
            cfg.elementRules.getOrElse(e) { ElementRule() } != ElementRule()
        }
        val matrixHdrRow = hRow(bottomMarginDp = 3)
        matrixHdrRow.addView(TextView(context).apply {
            text = s(R.string.pad_classic_matrix_title)
            textSize = 9.5f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(p.onSurfaceVariant)
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
        })
        matrixHdrRow.addView(makeChip(s(R.string.btn_reset_matrix), padH = 6, marginEndDp = 0) {
            if (customMatrixCnt > 0) {
                expandedShapeElemIdx = null
                expandedCondElemIdx = null
                onUpdate { cur -> cur.copy(elementRules = List(6) { ElementRule() }) }
            }
        }.also {
            it.textSize = 9f
            it.alpha = if (customMatrixCnt > 0) 1f else 0.48f
            styleChip(it, p.chipOffBg, if (customMatrixCnt > 0) p.primary else p.onSurfaceVariant, p.outline)
        })
        body.addView(matrixHdrRow)

        val hdrRow = hRow(bottomMarginDp = 3)
        listOf(
            s(R.string.col_hdr_elem) to 0.60f,
            s(R.string.col_hdr_shape) to 1.06f,
            s(R.string.col_hdr_priority) to 0.92f,
            s(R.string.col_hdr_timing) to 0.92f,
            s(R.string.col_hdr_cond) to 0.98f
        ).forEach { (title, w) ->
            hdrRow.addView(TextView(context).apply {
                text = title
                textSize = 9f
                typeface = Typeface.DEFAULT_BOLD
                gravity = Gravity.CENTER
                setTextColor(p.onSurfaceVariant)
                layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, w)
            })
        }
        body.addView(hdrRow)

        // 19 P&D-aware shape choices: separates total 全消 (cascade allowed) vs strict 首次全消 (Wave-1 clear)
        val padShapeChoices: List<Pair<TargetShape, Boolean>> = listOf(
            TargetShape.ANY to false,
            TargetShape.SPLIT_3 to false,
            TargetShape.COUNT_4 to false,
            TargetShape.COUNT_5 to false,
            TargetShape.COUNT_6 to false,
            TargetShape.COUNT_7 to false,
            TargetShape.COUNT_8 to false,
            TargetShape.COUNT_9 to false,
            TargetShape.ROW to false,
            TargetShape.COLUMN to false,
            TargetShape.CROSS to false,
            TargetShape.L_SHAPE to false,
            TargetShape.T_SHAPE to false,
            TargetShape.SQUARE_2X2 to false,
            TargetShape.SQUARE_3X3 to false,
            TargetShape.CONNECT_10 to false,
            TargetShape.CONNECT_12 to false,
            TargetShape.CLEAR_ALL to false,
            TargetShape.CLEAR_ALL to true
        )

        for (e in 0..5) {
            val er = cfg.elementRules.getOrElse(e) { ElementRule() }
            val dispShapeLabel = when {
                er.clearAllFirstWave -> s(R.string.shape_clear_all_first_wave)
                er.targetShape == TargetShape.CLEAR_ALL -> s(R.string.shape_all)
                else -> LocaleHelper.targetShapeLabel(lctx, er.targetShape)
            }
            val shapeSelected = er.clearAllFirstWave || er.targetShape != TargetShape.ANY
            val condParts = buildList {
                if (er.minMatchCount != 3) add(s(R.string.min_match_fmt, er.minMatchCount))
                when {
                    er.exactFirstWaveOrbs >= 0 -> add("=${er.exactFirstWaveOrbs}")
                    er.maxTotalOrbs >= 0 -> add("≤${er.maxTotalOrbs}")
                    er.minTotalOrbs > 0 || er.minFirstWaveOrbs > 0 -> add("≥${maxOf(er.minTotalOrbs, er.minFirstWaveOrbs)}")
                }
                if (er.minFirstWaveCombos > 0) add("≥${er.minFirstWaveCombos}组")
                if (er.requireEnchanted) add("+")
            }
            val condSummary = if (condParts.isEmpty()) s(R.string.min_match_fmt, 3) else condParts.joinToString("·")
            val hasCustomCond = condParts.isNotEmpty()
            val isShapeOpen = expandedShapeElemIdx == e
            val isCondOpen = expandedCondElemIdx == e

            fun commitRule(updated: ElementRule) {
                onUpdate { cur ->
                    cur.copy(elementRules = cur.elementRules.toMutableList().also { it[e] = updated })
                }
            }

            val row = hRow(bottomMarginDp = if (e == 5 && !isShapeOpen && !isCondOpen) 0 else 3)
            row.addView(makeElementBtn(e, true, p, weight = 0.60f, marginEndDp = 3) {})
            row.addView(makeToggle(dispShapeLabel, shapeSelected || isShapeOpen, p, weight = 1.06f, marginEndDp = 3) {
                expandedCondElemIdx = null
                expandedShapeElemIdx = if (isShapeOpen) null else e
                rebuildContent(preserveScroll = true)
            })
            row.addView(makeToggle(LocaleHelper.elementPriorityLabel(lctx, er.priority), er.priority != ElementPriority.NORMAL, p, weight = 0.92f, marginEndDp = 3) {
                val nxt = when (er.priority) {
                    ElementPriority.NORMAL -> ElementPriority.HIGH
                    ElementPriority.HIGH -> ElementPriority.KEEP_AT_LEAST_ONE
                    ElementPriority.KEEP_AT_LEAST_ONE -> ElementPriority.RESERVE
                    ElementPriority.RESERVE -> ElementPriority.NORMAL
                }
                commitRule(er.copy(priority = nxt))
            })
            row.addView(makeToggle(LocaleHelper.matchTimingLabel(lctx, er.timing), er.timing != MatchTiming.ANY, p, weight = 0.92f, marginEndDp = 3) {
                val nxt = when (er.timing) {
                    MatchTiming.ANY -> MatchTiming.MUST_FIRST_WAVE
                    MatchTiming.MUST_FIRST_WAVE -> MatchTiming.FORBID_FIRST_WAVE_ALLOW_CASCADE
                    MatchTiming.FORBID_FIRST_WAVE_ALLOW_CASCADE -> MatchTiming.FORBID_ALL
                    MatchTiming.FORBID_ALL -> MatchTiming.ANY
                }
                commitRule(er.copy(timing = nxt))
            })
            row.addView(makeToggle("$condSummary▾", hasCustomCond || isCondOpen, p, weight = 0.98f, marginEndDp = 0) {
                expandedShapeElemIdx = null
                expandedCondElemIdx = if (isCondOpen) null else e
                rebuildContent(preserveScroll = true)
            })
            body.addView(row)

            // Inline 19-Shape Picker (4 columns, zero dialog!)
            if (isShapeOpen) {
                val pickerBox = LinearLayout(context).apply {
                    orientation = LinearLayout.VERTICAL
                    val boxBg = if (p.isDark) Color.rgb(26, 31, 40) else Color.rgb(245, 248, 252)
                    background = roundedBg(boxBg, dp(8).toFloat(), LocaleHelper.elementBadgeArgb(e))
                    setPadding(dp(5), dp(5), dp(5), dp(5))
                    layoutParams = LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.MATCH_PARENT,
                        LinearLayout.LayoutParams.WRAP_CONTENT
                    ).apply { bottomMargin = if (e == 5) 0 else dp(4) }
                }
                val rows4 = padShapeChoices.chunked(4)
                rows4.forEachIndexed { rIdx, rowChoices ->
                    val shRow = hRow(bottomMarginDp = if (rIdx == rows4.lastIndex) 0 else 3)
                    rowChoices.forEachIndexed { cIdx, (sh, firstWaveOnly) ->
                        val choiceLbl = when {
                            firstWaveOnly -> s(R.string.shape_clear_all_first_wave)
                            sh == TargetShape.CLEAR_ALL -> s(R.string.shape_all)
                            else -> LocaleHelper.targetShapeLabel(lctx, sh)
                        }
                        val isCur = if (sh == TargetShape.CLEAR_ALL) {
                            er.targetShape == TargetShape.CLEAR_ALL && er.clearAllFirstWave == firstWaveOnly
                        } else {
                            !er.clearAllFirstWave && er.targetShape == sh
                        }
                        shRow.addView(makeToggle(choiceLbl, isCur, p, weight = 1f, marginEndDp = if (cIdx == rowChoices.lastIndex) 0 else 3) {
                            expandedShapeElemIdx = null
                            commitRule(er.copy(targetShape = sh, clearAllFirstWave = firstWaveOnly))
                        })
                    }
                    if (rowChoices.size < 4) {
                        repeat(4 - rowChoices.size) {
                            shRow.addView(View(context).apply { layoutParams = LinearLayout.LayoutParams(0, dp(1), 1f) })
                        }
                    }
                    pickerBox.addView(shRow)
                }
                body.addView(pickerBox)
            }

            // Inline Advanced Condition Micro-Panel (zero dialog!)
            if (isCondOpen) {
                val curThreshMode = when {
                    er.exactFirstWaveOrbs >= 0 -> 2
                    er.maxTotalOrbs >= 0 -> 3
                    er.minTotalOrbs > 0 || er.minFirstWaveOrbs > 0 -> 1
                    else -> 0
                }
                val curThreshNum = when (curThreshMode) {
                    1 -> maxOf(er.minTotalOrbs, er.minFirstWaveOrbs).coerceIn(1, 30)
                    2 -> er.exactFirstWaveOrbs.coerceIn(1, 30)
                    3 -> er.maxTotalOrbs.coerceIn(0, 30)
                    else -> 6
                }
                val condBox = LinearLayout(context).apply {
                    orientation = LinearLayout.VERTICAL
                    val boxBg = if (p.isDark) Color.rgb(26, 31, 40) else Color.rgb(245, 248, 252)
                    background = roundedBg(boxBg, dp(8).toFloat(), LocaleHelper.elementBadgeArgb(e))
                    setPadding(dp(6), dp(5), dp(6), dp(6))
                    layoutParams = LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.MATCH_PARENT,
                        LinearLayout.LayoutParams.WRAP_CONTENT
                    ).apply { bottomMargin = if (e == 5) 0 else dp(4) }
                }
                condBox.addView(makeSubLabel(s(R.string.matrix_cond_title, LocaleHelper.elementLabel(lctx, e)), p))
                val mmRow = hRow(bottomMarginDp = 3)
                for (m in 2..5) {
                    mmRow.addView(makeToggle(s(R.string.min_match_fmt, m), er.minMatchCount == m, p, weight = 1f, marginEndDp = if (m == 5) 0 else 3) {
                        commitRule(er.copy(minMatchCount = m))
                    })
                }
                condBox.addView(mmRow)

                val thRow = hRow(bottomMarginDp = 3)
                listOf(
                    0 to s(R.string.matrix_cond_any),
                    1 to s(R.string.matrix_cond_min_orbs_fmt, curThreshNum),
                    2 to s(R.string.matrix_cond_exact_orbs_fmt, curThreshNum),
                    3 to s(R.string.matrix_cond_max_orbs_fmt, curThreshNum)
                ).forEachIndexed { idx, (modeIdx, mLbl) ->
                    thRow.addView(makeToggle(mLbl, curThreshMode == modeIdx, p, weight = 1f, marginEndDp = if (idx == 3) 0 else 3) {
                        val n = curThreshNum.coerceIn(if (modeIdx == 3) 0 else 1, 30)
                        commitRule(
                            er.copy(
                                minFirstWaveOrbs = if (modeIdx == 1) n.coerceAtMost(15) else 0,
                                minTotalOrbs = if (modeIdx == 1) n else 0,
                                exactFirstWaveOrbs = if (modeIdx == 2) n else -1,
                                maxTotalOrbs = if (modeIdx == 3) n else -1
                            )
                        )
                    })
                }
                condBox.addView(thRow)
                if (curThreshMode != 0) {
                    condBox.addView(makeStepperRow("$curThreshNum ${s(R.string.unit_orbs)}", p, {
                        val nextN = (curThreshNum - 1).coerceIn(if (curThreshMode == 3) 0 else 1, 30)
                        commitRule(
                            er.copy(
                                minFirstWaveOrbs = if (curThreshMode == 1) nextN.coerceAtMost(15) else 0,
                                minTotalOrbs = if (curThreshMode == 1) nextN else 0,
                                exactFirstWaveOrbs = if (curThreshMode == 2) nextN else -1,
                                maxTotalOrbs = if (curThreshMode == 3) nextN else -1
                            )
                        )
                    }, {
                        val nextN = (curThreshNum + 1).coerceIn(1, 30)
                        commitRule(
                            er.copy(
                                minFirstWaveOrbs = if (curThreshMode == 1) nextN.coerceAtMost(15) else 0,
                                minTotalOrbs = if (curThreshMode == 1) nextN else 0,
                                exactFirstWaveOrbs = if (curThreshMode == 2) nextN else -1,
                                maxTotalOrbs = if (curThreshMode == 3) nextN else -1
                            )
                        )
                    }))
                }

                val grpRow = hRow(bottomMarginDp = 3)
                for (g in 0..3) {
                    val gLbl = if (g == 0) s(R.string.matrix_cond_any) else s(R.string.matrix_cond_groups_fmt, g)
                    grpRow.addView(makeToggle(gLbl, er.minFirstWaveCombos == g, p, weight = 1f, marginEndDp = if (g == 3) 0 else 3) {
                        commitRule(er.copy(minFirstWaveCombos = g))
                    })
                }
                condBox.addView(grpRow)

                val spCondRow = hRow(bottomMarginDp = 0)
                spCondRow.addView(makeToggle(s(R.string.shape_clear_all_first_wave), er.clearAllFirstWave, p, weight = 1f) {
                    val nextFw = !er.clearAllFirstWave
                    commitRule(
                        er.copy(
                            clearAllFirstWave = nextFw,
                            targetShape = if (nextFw) TargetShape.CLEAR_ALL else if (er.targetShape == TargetShape.CLEAR_ALL) TargetShape.ANY else er.targetShape
                        )
                    )
                })
                spCondRow.addView(makeToggle(s(R.string.matrix_cond_req_ench), er.requireEnchanted, p, weight = 1f, marginEndDp = 0) {
                    commitRule(er.copy(requireEnchanted = !er.requireEnchanted))
                })
                condBox.addView(spCondRow)
                body.addView(condBox)
            }
        }
    }

    // ==================== TAB 1: UNIFIED STRATEGY WORKBENCH (6 Distinct Bordered Group Cards!) ====================
    private fun buildUnifiedStrategyTab(p: OverlayPalette) {
        val cfg = activePreset.baseConfig
        val byId = activeChips.associateBy { it.id }
        val activeIds = byId.keys
        val goalLabel = LocaleHelper.goalSummary(lctx, cfg)

        // ---------- Sticky Compact Active Strategy & Wave-Shield Header Card (Dark & Light High-Contrast) ----------
        val topBg = if (p.isDark) Color.rgb(34, 30, 48) else Color.rgb(242, 236, 255)
        val topStroke = if (p.isDark) Color.argb(185, 148, 124, 224) else Color.argb(120, 123, 31, 162)
        val topTitleFg = if (p.isDark) Color.rgb(234, 226, 255) else Color.rgb(52, 24, 118)
        val topCard = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            background = roundedBg(topBg, dp(10).toFloat(), topStroke)
            setPadding(dp(8), dp(6), dp(8), dp(6))
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(8) }
        }
        val topBar = hRow(bottomMarginDp = if (activeChips.isNotEmpty()) 5 else 0)
        val activeBarSummary = if (activeChips.isNotEmpty()) {
            val shieldBrief = activeChips.take(2).joinToString(" / ") { LocaleHelper.formatWaveChipLabel(lctx, it) }
            "${s(R.string.unified_strategy_bar_title)} · $goalLabel · $shieldBrief"
        } else {
            "${s(R.string.unified_strategy_bar_title)} · $goalLabel"
        }
        topBar.addView(TextView(context).apply {
            text = activeBarSummary
            textSize = 10.5f
            typeface = Typeface.DEFAULT_BOLD
            maxLines = 2
            setTextColor(topTitleFg)
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply {
                marginEnd = dp(6)
            }
        })
        topBar.addView(makeChip(s(R.string.btn_reset_strategy), padH = 7, marginEndDp = 4) {
            expandedShapeElemIdx = null
            expandedCondElemIdx = null
            onResetStrategy()
        }.also { styleChip(it, p.chipOffBg, p.onSurface, p.outline) })
        if (activeChips.isNotEmpty()) {
            val clrBg = if (p.isDark) Color.rgb(92, 30, 38) else Color.rgb(255, 228, 232)
            val clrFg = if (p.isDark) Color.rgb(255, 206, 212) else Color.rgb(198, 40, 40)
            topBar.addView(makeChip(s(R.string.ov_clear_enemy_short, activeChips.size), padH = 6, marginEndDp = 4) {
                onClearWaveChips()
            }.also { styleChip(it, clrBg, clrFg, null) })
        }
        topBar.addView(makeHelpCircleView(p, ACCENT_PURPLE) {
            onShowDrawerHelp?.invoke(s(R.string.help_unified_strategy_title), s(R.string.help_unified_strategy_body))
        })
        topCard.addView(topBar)

        val hasAnyHint = activeVisualHints.hasMonochrome || activeVisualHints.hasDisguise
        if (activeChips.isNotEmpty() || bypassedGreySkills.isNotEmpty() || hasAnyHint) {
            if (activeChips.isNotEmpty()) {
                val chipScroll = HorizontalScrollView(context).apply { isHorizontalScrollBarEnabled = false }
                val chipRow = LinearLayout(context).apply { orientation = LinearLayout.HORIZONTAL }
                for (c in activeChips) {
                    val pfx = when {
                        c.fromKnowledgeFallback -> s(R.string.ov_kb_chip_prefix)
                        c.autoDetected -> s(R.string.ov_ai_chip_prefix)
                        else -> ""
                    }
                    val pillBg = when {
                        c.autoDetected && p.isDark -> Color.rgb(24, 58, 68)
                        c.autoDetected -> Color.rgb(224, 247, 250)
                        p.isDark -> Color.rgb(52, 46, 76)
                        else -> Color.WHITE
                    }
                    val pillFg = when {
                        c.autoDetected && p.isDark -> Color.rgb(156, 239, 248)
                        c.autoDetected -> Color.rgb(0, 86, 98)
                        p.isDark -> Color.rgb(242, 238, 255)
                        else -> Color.rgb(49, 27, 146)
                    }
                    val pillStroke = if (c.autoDetected) Color.rgb(0, 172, 193) else if (p.isDark) Color.argb(170, 179, 157, 219) else ACCENT_PURPLE
                    chipRow.addView(makeChip("$pfx${LocaleHelper.formatWaveChipLabel(lctx, c)} ×", padH = 6) {
                        ActiveStrategyStore.removeChip(c.id)
                    }.also {
                        styleChip(it, pillBg, pillFg, pillStroke)
                    })
                }
                chipScroll.addView(chipRow)
                topCard.addView(chipScroll)
            }
            if (bypassedGreySkills.isNotEmpty() || hasAnyHint) {
                val extraScroll = HorizontalScrollView(context).apply {
                    isHorizontalScrollBarEnabled = false
                    layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(4) }
                }
                val extraRow = LinearLayout(context).apply { orientation = LinearLayout.HORIZONTAL }
                if (activeVisualHints.hasMonochrome) {
                    extraRow.addView(makeChip("${s(R.string.ov_hint_monochrome_pill)} ×", padH = 6) {
                        ActiveStrategyStore.dismissVisualHint("monochrome")
                    }.also { styleChip(it, p.secondaryContainer, p.onSecondaryContainer, ACCENT_PURPLE) })
                }
                if (activeVisualHints.hasDisguise) {
                    extraRow.addView(makeChip(s(R.string.ov_hint_disguise_edit_pill), padH = 6, marginEndDp = 2) {
                        onToggleBoardEditor()
                    }.also { styleChip(it, p.secondaryContainer, p.onSecondaryContainer, ACCENT_AMBER) })
                    extraRow.addView(makeChip("×", padH = 5) {
                        ActiveStrategyStore.dismissVisualHint("disguise")
                    }.also { styleChip(it, p.secondaryContainer, p.onSecondaryContainer, ACCENT_AMBER) })
                }
                for (sk in bypassedGreySkills) {
                    extraRow.addView(makeChip("⊘ ${sk.titleZhTw.ifBlank { sk.chips.joinToString { it.label } }}", padH = 6) {
                        onRestoreBypassedSkill(sk)
                    }.also {
                        styleChip(it, p.chipOffBg, p.onSurfaceVariant, p.outline)
                    })
                }
                extraScroll.addView(extraRow)
                topCard.addView(extraScroll)
            }
        }
        contentHost.addView(topCard)

        // ---------- Compute Live Summary Badges for All 6 Cards ----------
        val composedCfg = RuleComposer.compose(
            activePreset,
            activeChips.map { WaveShieldCatalog.canonicalizeForComposer(it) }
        )
        val comboChipIds = setOf(
            "min_combo", "max_combo", "min_first_combo", "min_first_elem_combo",
            "exact_combo", "exact_first_combo", "wave1_same_kind", "wave1_distinct_kind",
            "zero_combo", "odd_combo", "even_combo", "no_cascade",
            "same_combo_elements", "second_wave_combo", "same_elem_combos", "equal_pair_light_dark"
        )
        val activeComboLabels = activeChips.filter { it.id in comboChipIds }.map { LocaleHelper.formatWaveChipLabel(lctx, it) }
        val card0Summary = buildList {
            add(LocaleHelper.goalSummary(lctx, cfg))
            addAll(activeComboLabels.take(2))
        }.joinToString(" · ")
        val card0Highlight = activeComboLabels.isNotEmpty() || cfg.goalMode != StrategyGoalMode.HIGH_COMBO

        val elemChipIds = setOf(
            "min_distinct_elements", "require_elements", "require_enchanted_elements", "three_elements", "five_elements", "five_elements_enchanted",
            "elem_burst_shield", "max_element_orbs", "keep_element_at_least_one",
            "anti_first_wave", "forbid_all", "clear_all_element", "unmatchable_elements",
            "digital_orb_count", "first_wave_full_clear", "any_enchanted_orb_shield", "race_orb_shield",
            "forbid_race_orb_shield", "exact_elem_orbs_shield", "temp_balance_shield",
            "char_orb_first_wave", "starting_buoy_shield", "forbid_weakened_orb", "luminous_orb_shield"
        )
        val activeElemLabels = activeChips.filter { it.id in elemChipIds }.map { LocaleHelper.formatWaveChipLabel(lctx, it) }
        val customMatrixCount = (0..5).count { e ->
            composedCfg.elementRules.getOrElse(e) { ElementRule() } != ElementRule()
        }
        val card1Summary = buildList {
            addAll(activeElemLabels.take(2))
            if (customMatrixCount > 0) add("${s(R.string.tag_custom_shape)}×$customMatrixCount")
        }.joinToString(" · ").ifEmpty { s(R.string.ov_card_none_set) }
        val card1Highlight = activeElemLabels.isNotEmpty() || customMatrixCount > 0

        val shapeChipIds = setOf(
            "puzzle_shield", "strict_puzzle", "loose_puzzle", "enchanted_puzzle",
            "cross_shield", "cross_shield_2", "cross_shield_3", "forbid_cross",
            "l_shape", "t_shape", "square_2x2", "square_3x3", "all_columns_ameliorate"
        )
        val activeShapeLabels = activeChips.filter { it.id in shapeChipIds }.map { LocaleHelper.formatWaveChipLabel(lctx, it) }
        val colEnabledCnt = cfg.columnRules.take(6).count { it.enabled }
        val rowEnabledCnt = cfg.rowRules.take(5).count { it.enabled }
        val card2Summary = buildList {
            addAll(activeShapeLabels.take(2))
            if (colEnabledCnt > 0) add("${s(R.string.tag_col_amel)}×$colEnabledCnt")
            if (rowEnabledCnt > 0) add("横×$rowEnabledCnt")
        }.joinToString(" · ").ifEmpty { s(R.string.ov_card_none_set) }
        val card2Highlight = activeShapeLabels.isNotEmpty() || colEnabledCnt > 0 || rowEnabledCnt > 0

        val pathChipIds = setOf("traffic_light", "zero_trail_burning", "trail_corrosion", "step_hurt_minimize", "char_orb_terrain", "weijian_burst")
        val activePathLabels = activeChips.filter { it.id in pathChipIds }.map { LocaleHelper.formatWaveChipLabel(lctx, it) }
        val card3Summary = buildList {
            addAll(activePathLabels.take(2))
            if (cfg.maxBurningTileHurts > 0) add("燃≤${cfg.maxBurningTileHurts}")
            if (cfg.allowHitWeatheredToClear) add(s(R.string.switch_hit_weathered).take(6))
        }.joinToString(" · ").ifEmpty { s(R.string.ov_card_none_set) }
        val card3Highlight = activePathLabels.isNotEmpty() || cfg.allowHitWeatheredToClear || cfg.maxBurningTileHurts > 0 || cfg.maxMiasmaHits > 0

        val effSteps = if (cfg.useSystemSteps) settings.maxSteps else cfg.maxSteps
        val effBeam = if (cfg.useSystemBeam) settings.beamWidth else cfg.beamWidth
        val exactStepsChip = byId["exact_steps"]
        val stepLimitChip = byId["step_limit"]
        val stepRangeChip = byId["step_range"]
        val card4Summary = buildList {
            if (exactStepsChip != null) add(LocaleHelper.formatWaveChipLabel(lctx, exactStepsChip))
            else if (stepRangeChip != null) add(LocaleHelper.formatWaveChipLabel(lctx, stepRangeChip))
            else if (stepLimitChip != null) add(s(R.string.ov_step_limit_short, stepLimitChip.paramInt))
            else add("$effSteps${s(R.string.unit_steps)}")
            byId["start_element_shield"]?.let { add(LocaleHelper.formatWaveChipLabel(lctx, it)) }
            add(s(R.string.tag_beam_fmt, effBeam))
            if ("traffic_light" in activeIds) add(s(R.string.shield_traffic_light))
            if (cfg.useCharacterOrb) add(s(R.string.tag_char_orb_fmt, cfg.characterOrbCol + 1))
        }.joinToString(" · ")
        val card4Highlight = exactStepsChip != null || stepRangeChip != null || stepLimitChip != null || "traffic_light" in activeIds ||
            "start_element_shield" in activeIds || !cfg.useSystemSteps || !cfg.useSystemBeam || !cfg.useSystemDiagonal || cfg.useCharacterOrb || cfg.startPreset != StartPointPreset.ANY

        val isHeartAll = (cfg.compatibleLinkMask.getOrElse(5) { 1 shl 5 } and 0x3F) == 0x3F
        val isLightDark = ((cfg.compatibleLinkMask.getOrElse(3) { 1 shl 3 } and (1 shl 4)) != 0) && !isHeartAll
        val isWfg = ((cfg.compatibleLinkMask.getOrElse(0) { 1 shl 0 } and (1 shl 1)) != 0) && !isHeartAll
        val card5Summary = buildList {
            if (isHeartAll) add(s(R.string.link_heart_all))
            if (isLightDark) add(s(R.string.link_light_dark))
            if (isWfg) add(s(R.string.link_wfg))
            if (cfg.forceSplitThree) add(s(R.string.tag_split_three))
            if (cfg.firstWaveOnlyScoring) add(s(R.string.tag_first_only))
            if (cfg.allowDiagonalMatch) add(s(R.string.tag_diag_match))
        }.joinToString(" · ").ifEmpty { s(R.string.ov_card_none_set) }
        val card5Highlight = isHeartAll || isLightDark || isWfg || cfg.forceSplitThree || cfg.firstWaveOnlyScoring || cfg.allowDiagonalMatch

        // ==================== CARD ①: 目标与连击 (Indigo) ====================
        addAccordionGroupCard(0, s(R.string.ov_card_goal_combo), card0Summary, card0Highlight, ACCENT_INDIGO, p, R.string.help_combo_shield_title, R.string.help_goal_combo_full_body)?.let { body ->
            buildGoalAndComboCardBody(body, cfg, byId, activeIds, p)
        }

        // ==================== CARD ②: 属性与珠数 (Teal) ====================
        addAccordionGroupCard(1, s(R.string.ov_card_elem_count), card1Summary, card1Highlight, ACCENT_TEAL, p, R.string.help_elem_count_title, R.string.help_elem_matrix_full_body)?.let { body ->
            buildElementAndCountCardBody(body, cfg, composedCfg, byId, activeIds, p)
        }

        // ==================== CARD ③: 拼图与形状 (Amber) ====================
        addAccordionGroupCard(2, s(R.string.ov_card_puzzle_shape), card2Summary, card2Highlight, ACCENT_AMBER, p, R.string.help_puzzle_shape_title, R.string.help_puzzle_shape_full_body)?.let { body ->
            buildPuzzleAndShapeCardBody(body, cfg, byId, activeIds, p)
        }

        // ==================== CARD ④: 路径与地形 (Crimson) ====================
        addAccordionGroupCard(3, s(R.string.ov_card_path_safety), card3Summary, card3Highlight, ACCENT_CRIMSON, p, R.string.help_path_hazard_title, R.string.help_path_hazard_full_body)?.let { body ->
            buildPathAndSafetyCardBody(body, cfg, byId, activeIds, p)
        }

        // ==================== CARD ⑤: 预算与起手 (Blue) ====================
        addAccordionGroupCard(4, s(R.string.ov_card_budget_start), card4Summary, card4Highlight, ACCENT_BLUE, p, R.string.help_basic_steps_title, R.string.help_budget_start_full_body)?.let { body ->
            buildBudgetAndStartCardBody(body, cfg, byId, activeIds, p)
        }

        // ==================== CARD ⑥: 队长与特性 (Purple) ====================
        addAccordionGroupCard(5, s(R.string.ov_card_leader_traits), card5Summary, card5Highlight, ACCENT_PURPLE, p, R.string.help_strategy_switches_title, R.string.help_leader_traits_full_body)?.let { body ->
            buildLeaderAndTraitsCardBody(body, cfg, isHeartAll, isLightDark, isWfg, p)
        }
    }

    private fun buildGoalAndComboCardBody(
        body: LinearLayout,
        cfg: RuleConfig,
        byId: Map<String, WaveShieldChip>,
        activeIds: Set<String>,
        p: OverlayPalette
    ) {
        // Sub-group A: Global Goal N/X
        body.addView(makeSubLabel(s(R.string.section_goal_mode), p))
        val goalGroup = cfg.goalMode.normalizedGroup()
        val curGoalN = if (cfg.goalMode == goalGroup) cfg.goalParamN else cfg.goalMode.defaultParamN()
        val curGoalX = if (cfg.goalMode == goalGroup) cfg.goalParamX else cfg.goalMode.defaultParamX()
        val gModes = listOf(
            StrategyGoalMode.HIGH_COMBO, StrategyGoalMode.N_COLOR_BALANCE,
            StrategyGoalMode.N_COLOR_ALL, StrategyGoalMode.SINGLE_COLOR_X_ORBS, StrategyGoalMode.MULTI_COLOR_X_ORBS
        )
        val gRow1 = hRow(bottomMarginDp = 4)
        gModes.take(3).forEachIndexed { idx, gm ->
            gRow1.addView(makeToggle(LocaleHelper.goalModeLabel(lctx, gm), goalGroup == gm, p, weight = 1f, marginEndDp = if (idx == 2) 0 else 4) {
                onUpdateActivePresetConfig { it.copy(goalMode = gm, goalParamN = curGoalN.coerceIn(2, 5), goalParamX = curGoalX.coerceIn(4, 9), goalElementsMask = 0) }
            })
        }
        body.addView(gRow1)
        val gRow2 = hRow(bottomMarginDp = 4)
        gModes.drop(3).forEachIndexed { idx, gm ->
            gRow2.addView(makeToggle(LocaleHelper.goalModeLabel(lctx, gm), goalGroup == gm, p, weight = 1f, marginEndDp = if (idx == 1) 0 else 4) {
                onUpdateActivePresetConfig { it.copy(goalMode = gm, goalParamN = curGoalN.coerceIn(2, 5), goalParamX = curGoalX.coerceIn(4, 9), goalElementsMask = 0) }
            })
        }
        body.addView(gRow2)
        if (goalGroup == StrategyGoalMode.N_COLOR_BALANCE || goalGroup == StrategyGoalMode.N_COLOR_ALL || goalGroup == StrategyGoalMode.MULTI_COLOR_X_ORBS) {
            val nRange = if (goalGroup == StrategyGoalMode.N_COLOR_ALL) 2..6 else 2..5
            val nRow = hRow(bottomMarginDp = 4)
            nRange.forEach { n ->
                nRow.addView(makeToggle(s(R.string.goal_unit_colors, n), curGoalN == n, p, weight = 1f, marginEndDp = if (n == nRange.last) 0 else 3) {
                    onUpdateActivePresetConfig { it.copy(goalMode = goalGroup, goalParamN = n, goalElementsMask = 0) }
                })
            }
            body.addView(nRow)
        }
        if (goalGroup == StrategyGoalMode.SINGLE_COLOR_X_ORBS || goalGroup == StrategyGoalMode.MULTI_COLOR_X_ORBS) {
            val xRow = hRow(bottomMarginDp = 4)
            for (x in 4..9) {
                xRow.addView(makeToggle(s(R.string.goal_unit_orbs, x), curGoalX == x, p, weight = 1f, marginEndDp = if (x == 9) 0 else 3) {
                    onUpdateActivePresetConfig { it.copy(goalMode = goalGroup, goalParamX = x) }
                })
            }
            body.addView(xRow)
        }
        if (goalGroup == StrategyGoalMode.SINGLE_COLOR_X_ORBS) {
            val tRow = hRow(bottomMarginDp = 4)
            tRow.addView(makeToggle(s(R.string.puzzle_elem_any), cfg.goalTargetElement < 0, p, weight = 1.45f) {
                onUpdateActivePresetConfig { it.copy(goalMode = goalGroup, goalTargetElement = -1) }
            })
            for (e in 0..5) {
                tRow.addView(makeElementBtn(e, cfg.goalTargetElement == e, p, weight = 1f, marginEndDp = if (e == 5) 0 else 3) {
                    onUpdateActivePresetConfig { it.copy(goalMode = goalGroup, goalTargetElement = e) }
                })
            }
            body.addView(tRow)
        }

        // Sub-group B: Combo Shield Primary Rule
        body.addView(makeSubDivider(p))
        body.addView(makeSubLabel(s(R.string.section_combo_shield), p))
        val curComboMode = when {
            "min_combo" in activeIds -> "min_combo"
            "max_combo" in activeIds -> "max_combo"
            "min_first_combo" in activeIds -> "min_first_combo"
            "min_first_elem_combo" in activeIds -> "min_first_elem_combo"
            "exact_combo" in activeIds -> "exact_combo"
            "exact_first_combo" in activeIds -> "exact_first_combo"
            "wave1_same_kind" in activeIds -> "wave1_same_kind"
            "wave1_distinct_kind" in activeIds -> "wave1_distinct_kind"
            "zero_combo" in activeIds -> "zero_combo"
            "odd_combo" in activeIds -> "odd_combo"
            "even_combo" in activeIds -> "even_combo"
            else -> "none"
        }
        fun applyCombo(mode: String) {
            ActiveStrategyStore.removeChip("first_wave_only")
            val chip = when (mode) {
                "min_combo" -> WaveShieldChip("min_combo", "${s(R.string.combo_type_min_total)} ≥$minTotalComboVal", ShieldCategory.COMBO, paramInt = minTotalComboVal)
                "max_combo" -> WaveShieldChip("max_combo", "${s(R.string.combo_type_max_total)} ≤$maxTotalComboVal", ShieldCategory.COMBO, paramInt = maxTotalComboVal)
                "min_first_combo" -> WaveShieldChip("min_first_combo", "${s(R.string.combo_type_min_first)} ≥$minFirstComboVal", ShieldCategory.COMBO, paramInt = minFirstComboVal)
                "min_first_elem_combo" -> WaveShieldChip("min_first_elem_combo", "${s(R.string.combo_type_min_first_elem)} ≥$minFirstElemVal", ShieldCategory.COMBO, paramInt = minFirstElemVal)
                "exact_combo" -> WaveShieldChip("exact_combo", "${s(R.string.combo_type_exact_total)} $exactTotalComboVal", ShieldCategory.COMBO, paramInt = exactTotalComboVal)
                "exact_first_combo" -> WaveShieldChip("exact_first_combo", "${s(R.string.combo_type_exact_first)} $exactFirstComboVal", ShieldCategory.COMBO, paramInt = exactFirstComboVal)
                "wave1_same_kind" -> WaveShieldChip("wave1_same_kind", "${s(R.string.combo_type_wave1_same_kind)} $wave1KindVal", ShieldCategory.COMBO, paramInt = wave1KindVal)
                "wave1_distinct_kind" -> WaveShieldChip("wave1_distinct_kind", "${s(R.string.combo_type_wave1_distinct_kind)} $wave1KindVal", ShieldCategory.COMBO, paramInt = wave1KindVal)
                "zero_combo" -> {
                    listOf(
                        "same_combo_elements", "second_wave_combo", "same_elem_combos", "equal_pair_light_dark",
                        "first_wave_full_clear", "digital_orb_count", "elem_burst_shield",
                        "any_enchanted_orb_shield", "race_orb_shield", "char_orb_first_wave", "starting_buoy_shield", "luminous_orb_shield"
                    ).forEach { ActiveStrategyStore.removeChip(it) }
                    WaveShieldChip("zero_combo", s(R.string.combo_type_zero), ShieldCategory.COMBO)
                }
                "odd_combo" -> WaveShieldChip("odd_combo", s(R.string.combo_type_odd), ShieldCategory.COMBO, paramInt = if (parityFirstOnly) 0 else 1)
                "even_combo" -> WaveShieldChip("even_combo", s(R.string.combo_type_even), ShieldCategory.COMBO, paramInt = if (parityFirstOnly) 0 else 1)
                else -> null
            }
            ActiveStrategyStore.replaceGroup(WaveShieldCatalog.COMBO_EXCLUSIVE_IDS, chip)
        }
        fun isAi(id: String): Boolean = byId[id]?.autoDetected == true
        val cRow1 = hRow(bottomMarginDp = 4)
        listOf("none" to s(R.string.combo_type_none), "min_combo" to s(R.string.combo_type_min_total), "min_first_combo" to s(R.string.combo_type_min_first), "min_first_elem_combo" to s(R.string.combo_type_min_first_elem))
            .forEachIndexed { i, (id, lbl) -> cRow1.addView(makeToggle(lbl, curComboMode == id, p, weight = 1f, marginEndDp = if (i == 3) 0 else 3, aiHighlighted = id != "none" && curComboMode == id && isAi(id)) { applyCombo(id) }) }
        body.addView(cRow1)
        val cRow2 = hRow(bottomMarginDp = 4)
        listOf("max_combo" to s(R.string.combo_type_max_total), "exact_combo" to s(R.string.combo_type_exact_total), "exact_first_combo" to s(R.string.combo_type_exact_first), "zero_combo" to s(R.string.combo_type_zero))
            .forEachIndexed { i, (id, lbl) -> cRow2.addView(makeToggle(lbl, curComboMode == id, p, weight = 1f, marginEndDp = if (i == 3) 0 else 3, aiHighlighted = curComboMode == id && isAi(id)) { applyCombo(id) }) }
        body.addView(cRow2)
        val cRow3 = hRow(bottomMarginDp = 4)
        listOf("wave1_same_kind" to s(R.string.combo_type_wave1_same_kind), "wave1_distinct_kind" to s(R.string.combo_type_wave1_distinct_kind), "odd_combo" to s(R.string.combo_type_odd), "even_combo" to s(R.string.combo_type_even))
            .forEachIndexed { i, (id, lbl) -> cRow3.addView(makeToggle(lbl, curComboMode == id, p, weight = 1f, marginEndDp = if (i == 3) 0 else 3, aiHighlighted = curComboMode == id && isAi(id)) { applyCombo(id) }) }
        body.addView(cRow3)

        if (curComboMode in setOf("min_combo", "max_combo", "min_first_combo", "min_first_elem_combo", "exact_combo", "exact_first_combo", "wave1_same_kind", "wave1_distinct_kind")) {
            val activeVal = when (curComboMode) {
                "min_combo" -> minTotalComboVal
                "max_combo" -> maxTotalComboVal
                "min_first_combo" -> minFirstComboVal
                "min_first_elem_combo" -> minFirstElemVal
                "exact_combo" -> exactTotalComboVal
                "exact_first_combo" -> exactFirstComboVal
                else -> wave1KindVal
            }
            fun stepC(delta: Int) {
                when (curComboMode) {
                    "min_combo" -> minTotalComboVal = (minTotalComboVal + delta).coerceIn(1, 15)
                    "max_combo" -> maxTotalComboVal = (maxTotalComboVal + delta).coerceIn(1, 20)
                    "min_first_combo" -> minFirstComboVal = (minFirstComboVal + delta).coerceIn(1, 12)
                    "min_first_elem_combo" -> minFirstElemVal = (minFirstElemVal + delta).coerceIn(1, 12)
                    "exact_combo" -> exactTotalComboVal = (exactTotalComboVal + delta).coerceIn(1, 15)
                    "exact_first_combo" -> exactFirstComboVal = (exactFirstComboVal + delta).coerceIn(1, 12)
                    "wave1_same_kind", "wave1_distinct_kind" -> wave1KindVal = (wave1KindVal + delta).coerceIn(1, 10)
                }
                applyCombo(curComboMode)
            }
            val valText = when {
                curComboMode == "max_combo" -> s(R.string.combo_value_max_fmt, activeVal)
                curComboMode.startsWith("min") -> s(R.string.combo_value_min_fmt, activeVal)
                else -> s(R.string.combo_value_exact_fmt, activeVal)
            }
            body.addView(makeStepperRow(valText, p, { stepC(-1) }, { stepC(+1) }))
        } else if (curComboMode == "odd_combo" || curComboMode == "even_combo") {
            val pRow = hRow(bottomMarginDp = 4)
            pRow.addView(makeToggle(s(R.string.combo_parity_scope_first), parityFirstOnly, p, weight = 1f) { parityFirstOnly = true; applyCombo(curComboMode) })
            pRow.addView(makeToggle(s(R.string.combo_parity_scope_total), !parityFirstOnly, p, weight = 1f, marginEndDp = 0) { parityFirstOnly = false; applyCombo(curComboMode) })
            body.addView(pRow)
        }

        if (curComboMode != "zero_combo") {
            body.addView(makeSubLabel(s(R.string.combo_extra_header), p))
            fun upsertW2(n: Int, exact: Boolean) {
                val packed = n.coerceIn(1, 6) or (if (exact) 0x100 else 0)
                val lbl = s(if (exact) R.string.combo_second_wave_exact_fmt else R.string.combo_extra_second_wave, n)
                onUpsertWaveChip(WaveShieldChip("second_wave_combo", lbl, ShieldCategory.COMBO, paramInt = packed))
            }
            fun upsertSameEl(n: Int, target: Int) {
                val m = if (target in 0..5) (1 shl target) else 0
                onUpsertWaveChip(WaveShieldChip("same_elem_combos", s(R.string.combo_extra_same_elem, n), ShieldCategory.COMBO, paramInt = n, paramElementMask = m))
            }
            val exRow1 = hRow(bottomMarginDp = 4)
            exRow1.addView(makeToggle(s(R.string.combo_extra_same_c), "same_combo_elements" in activeIds, p, weight = 1f, aiHighlighted = isAi("same_combo_elements")) {
                onToggleWaveChip(WaveShieldChip("same_combo_elements", s(R.string.combo_extra_same_c), ShieldCategory.COMBO))
            })
            exRow1.addView(makeToggle(s(R.string.shield_no_cascade), "no_cascade" in activeIds, p, weight = 1f, aiHighlighted = isAi("no_cascade")) {
                onToggleWaveChip(WaveShieldChip("no_cascade", s(R.string.shield_no_cascade), ShieldCategory.COMBO))
            })
            val w2Lbl = s(if (secondWaveExact) R.string.combo_second_wave_exact_fmt else R.string.combo_extra_second_wave, secondWaveVal)
            exRow1.addView(makeToggle(w2Lbl, "second_wave_combo" in activeIds, p, weight = 1f, marginEndDp = 0, aiHighlighted = isAi("second_wave_combo")) {
                if ("second_wave_combo" in activeIds) ActiveStrategyStore.removeChip("second_wave_combo")
                else upsertW2(secondWaveVal, secondWaveExact)
            })
            body.addView(exRow1)
            val exRow2 = hRow(bottomMarginDp = 4)
            exRow2.addView(makeToggle(s(R.string.combo_extra_same_elem, sameElemGroupsVal), "same_elem_combos" in activeIds, p, weight = 1f, aiHighlighted = isAi("same_elem_combos")) {
                if ("same_elem_combos" in activeIds) ActiveStrategyStore.removeChip("same_elem_combos")
                else upsertSameEl(sameElemGroupsVal, sameElemTarget)
            })
            val eqJoined = (0..5).filter { (equalElemsMask and (1 shl it)) != 0 }.joinToString("=") { LocaleHelper.elementLabel(lctx, it) }
            val eqLbl = s(R.string.combo_extra_equal_multi_fmt, eqJoined)
            exRow2.addView(makeToggle(eqLbl, "equal_pair_light_dark" in activeIds, p, weight = 1f, marginEndDp = 0, aiHighlighted = isAi("equal_pair_light_dark")) {
                onToggleWaveChip(WaveShieldChip("equal_pair_light_dark", eqLbl, ShieldCategory.COMBO, paramElementMask = 0x100 or equalElemsMask))
            })
            body.addView(exRow2)
            if ("second_wave_combo" in activeIds) {
                val w2ModeRow = hRow(bottomMarginDp = 3)
                w2ModeRow.addView(makeToggle(s(R.string.combo_second_wave_mode_min), !secondWaveExact, p, weight = 1f) {
                    secondWaveExact = false; upsertW2(secondWaveVal, false)
                })
                w2ModeRow.addView(makeToggle(s(R.string.combo_second_wave_mode_exact), secondWaveExact, p, weight = 1f, marginEndDp = 0) {
                    secondWaveExact = true; upsertW2(secondWaveVal, true)
                })
                body.addView(w2ModeRow)
                val w2ValText = s(if (secondWaveExact) R.string.combo_value_exact_fmt else R.string.combo_value_min_fmt, secondWaveVal)
                body.addView(makeStepperRow(w2ValText, p, {
                    secondWaveVal = (secondWaveVal - 1).coerceIn(1, 6); upsertW2(secondWaveVal, secondWaveExact)
                }, {
                    secondWaveVal = (secondWaveVal + 1).coerceIn(1, 6); upsertW2(secondWaveVal, secondWaveExact)
                }))
            }
            if ("same_elem_combos" in activeIds) {
                body.addView(makeStepperRow(s(R.string.combo_value_exact_fmt, sameElemGroupsVal), p, {
                    sameElemGroupsVal = (sameElemGroupsVal - 1).coerceIn(2, 6); upsertSameEl(sameElemGroupsVal, sameElemTarget)
                }, {
                    sameElemGroupsVal = (sameElemGroupsVal + 1).coerceIn(2, 6); upsertSameEl(sameElemGroupsVal, sameElemTarget)
                }))
                val seRow = hRow(bottomMarginDp = 4)
                seRow.addView(makeToggle(s(R.string.puzzle_elem_any), sameElemTarget < 0, p, weight = 1.45f, marginEndDp = 3) {
                    sameElemTarget = -1; upsertSameEl(sameElemGroupsVal, -1)
                })
                for (e in 0..5) {
                    seRow.addView(makeElementBtn(e, sameElemTarget == e, p, weight = 1f, marginEndDp = if (e == 5) 0 else 3, aiHighlighted = isAi("same_elem_combos")) {
                        sameElemTarget = e; upsertSameEl(sameElemGroupsVal, e)
                    })
                }
                body.addView(seRow)
            }
            if ("equal_pair_light_dark" in activeIds) {
                val eqRow = hRow(bottomMarginDp = 4)
                for (e in 0..5) {
                    val bit = 1 shl e
                    eqRow.addView(makeElementBtn(e, (equalElemsMask and bit) != 0, p, weight = 1f, marginEndDp = if (e == 5) 0 else 3, aiHighlighted = isAi("equal_pair_light_dark")) {
                        val next = equalElemsMask xor bit
                        if (Integer.bitCount(next) >= 2) {
                            equalElemsMask = next
                            val joined = (0..5).filter { (next and (1 shl it)) != 0 }.joinToString("=") { LocaleHelper.elementLabel(lctx, it) }
                            val lbl = s(R.string.combo_extra_equal_multi_fmt, joined)
                            onUpsertWaveChip(WaveShieldChip("equal_pair_light_dark", lbl, ShieldCategory.COMBO, paramElementMask = 0x100 or next))
                        }
                    })
                }
                body.addView(eqRow)
            }
        }

        // Sub-group C: Multi-Orb Policy & Search Tendency
        body.addView(makeSubDivider(p))
        body.addView(makeSubLabel(s(R.string.section_match_policy), p))
        val polRow1 = hRow(bottomMarginDp = 4)
        listOf(FourPlusPolicy.MAX_COMBO to s(R.string.policy_max_combo), FourPlusPolicy.MAX_ORBS to s(R.string.policy_max_orbs), FourPlusPolicy.SINGLE_GROUP to s(R.string.policy_single_group))
            .forEachIndexed { idx, (pol, lbl) ->
                polRow1.addView(makeToggle(lbl, cfg.fourPlusPolicy == pol, p, weight = 1f, marginEndDp = if (idx == 2) 0 else 4) {
                    onUpdateActivePresetConfig { it.copy(fourPlusPolicy = pol) }
                })
            }
        body.addView(polRow1)
        val polRow2 = hRow(bottomMarginDp = 0)
        polRow2.addView(makeToggle(s(R.string.policy_not_enough_keep), cfg.notEnoughPolicy == NotEnoughPolicy.KEEP, p, weight = 1.1f) {
            onUpdateActivePresetConfig { it.copy(notEnoughPolicy = if (it.notEnoughPolicy == NotEnoughPolicy.KEEP) NotEnoughPolicy.MATCH_ANYWAY else NotEnoughPolicy.KEEP) }
        })
        polRow2.addView(makeToggle(s(R.string.policy_best_result), !cfg.earlyStopOnGoal, p, weight = 0.85f) {
            onUpdateActivePresetConfig { it.copy(earlyStopOnGoal = false) }
        })
        polRow2.addView(makeToggle(s(R.string.policy_first_result), cfg.earlyStopOnGoal, p, weight = 0.85f, marginEndDp = 0) {
            onUpdateActivePresetConfig { it.copy(earlyStopOnGoal = true) }
        })
        body.addView(polRow2)
    }

    private fun buildElementAndCountCardBody(
        body: LinearLayout,
        cfg: RuleConfig,
        composedCfg: RuleConfig,
        byId: Map<String, WaveShieldChip>,
        activeIds: Set<String>,
        p: OverlayPalette
    ) {
        val legacyReqIds = buildSet {
            add("require_elements"); add("three_elements"); add("five_elements"); add("five_elements_enchanted")
            for (e in 0..5) { add("require_elem_$e"); add("require_ench_$e") }
        }
        fun readMask(id: String): Int {
            var m = byId[id]?.paramElementMask ?: 0
            for (e in 0..5) if ("${id}_$e" in activeIds) m = m or (1 shl e)
            return m
        }
        fun writeLimit(id: String, prefix: String, m: Int) {
            val lset = buildSet { add(id); for (i in 0..5) add("${id}_$i") }
            if (m == 0) ActiveStrategyStore.replaceGroup(lset, null)
            else {
                val names = (0..5).filter { (m and (1 shl it)) != 0 }.joinToString("") { LocaleHelper.elementLabel(lctx, it) }
                ActiveStrategyStore.replaceGroup(lset, WaveShieldChip(id, "$prefix:$names", ShieldCategory.COUNT_AND_ELEMENT, paramElementMask = m))
            }
        }
        fun writeReq(reqMask: Int, enchMask: Int) {
            val cReq = reqMask and 0x3F
            val cEnch = enchMask and cReq
            if (cReq == 0) ActiveStrategyStore.replaceGroup(legacyReqIds, null)
            else {
                val names = (0..5).filter { (cReq and (1 shl it)) != 0 }.joinToString("") { idx ->
                    val n = LocaleHelper.elementLabel(lctx, idx)
                    if ((cEnch and (1 shl idx)) != 0) "$n+" else n
                }
                ActiveStrategyStore.replaceGroup(
                    legacyReqIds,
                    WaveShieldChip("require_elements", names, ShieldCategory.COUNT_AND_ELEMENT, paramInt = if (cEnch == cReq && cEnch != 0) 1 else 0, paramElementMask = cReq or (cEnch shl 8))
                )
            }
        }

        fun isAi(id: String): Boolean = byId[id]?.autoDetected == true
        val reqAi = listOf("require_elements", "three_elements", "five_elements", "five_elements_enchanted").any { isAi(it) }

        // Sub-group A: Min Distinct + Required + Per-Color Enchanted
        body.addView(makeSubLabel(s(R.string.elem_min_distinct_label), p))
        val curMinDist = byId["min_distinct_elements"]?.paramInt ?: 0
        val distRow = hRow(bottomMarginDp = 4)
        listOf(0, 2, 3, 4, 5, 6).forEachIndexed { idx, cnt ->
            val lbl = if (cnt == 0) s(R.string.elem_min_distinct_any) else s(R.string.elem_min_distinct_fmt, cnt)
            distRow.addView(makeToggle(lbl, curMinDist == cnt, p, weight = 1f, marginEndDp = if (idx == 5) 0 else 3, aiHighlighted = cnt > 0 && curMinDist == cnt && isAi("min_distinct_elements")) {
                if (curMinDist != cnt) ActiveStrategyStore.replaceGroup(legacyReqIds, null)
                if (cnt == 0) ActiveStrategyStore.removeChip("min_distinct_elements")
                else onUpsertWaveChip(WaveShieldChip("min_distinct_elements", s(R.string.elem_min_distinct_fmt, cnt), ShieldCategory.COUNT_AND_ELEMENT, paramInt = cnt))
            })
        }
        body.addView(distRow)

        val rawReq = byId["require_elements"]?.paramElementMask ?: 0
        var effReq = rawReq and 0x3F
        if ("three_elements" in activeIds) effReq = effReq or 0x07
        if ("five_elements" in activeIds || "five_elements_enchanted" in activeIds) effReq = effReq or 0x1F
        val perEnch = (rawReq ushr 8) and 0x3F
        var effEnch = if (perEnch != 0) perEnch else if ((byId["require_elements"]?.paramInt ?: 0) == 1) effReq else 0
        if ("five_elements_enchanted" in activeIds) effEnch = effEnch or 0x1F
        effEnch = effEnch and effReq

        val antiMask = readMask("anti_first_wave")
        val forbidMask = readMask("forbid_all")
        val clearMask = readMask("clear_all_element")
        val keepOneMask = readMask("keep_element_at_least_one")
        val unmatchMask = readMask("unmatchable_elements")

        body.addView(makeSubLabel("${s(R.string.elem_req_label)} / ${s(R.string.elem_req_ench_row)}", p))
        val reqRow = hRow(bottomMarginDp = 3)
        for (e in 0..5) {
            val bit = 1 shl e
            reqRow.addView(makeElementBtn(e, (effReq and bit) != 0, p, weight = 1f, marginEndDp = if (e == 5) 0 else 3, aiHighlighted = reqAi) {
                val nReq = effReq xor bit
                val adding = (nReq and bit) != 0
                val nEnch = if (adding) effEnch else (effEnch and bit.inv())
                if (adding && (forbidMask and bit) != 0) writeLimit("forbid_all", s(R.string.elem_limit_forbid), forbidMask and bit.inv())
                writeReq(nReq, nEnch)
            })
        }
        body.addView(reqRow)
        val enchRow = hRow(bottomMarginDp = 4)
        for (e in 0..5) {
            val bit = 1 shl e
            val on = (effEnch and bit) != 0
            enchRow.addView(makeElementBtn(e, on, p, suffix = "+", weight = 1f, marginEndDp = if (e == 5) 0 else 3, aiHighlighted = reqAi) {
                val turningOn = !on
                val nReq = if (turningOn) (effReq or bit) else effReq
                val nEnch = if (turningOn) (effEnch or bit) else (effEnch and bit.inv())
                if (turningOn && (forbidMask and bit) != 0) writeLimit("forbid_all", s(R.string.elem_limit_forbid), forbidMask and bit.inv())
                writeReq(nReq, nEnch)
            })
        }
        body.addView(enchRow)

        // Sub-group B: Single-Color Burst (3..30 orbs) & Max Element Orbs Shield (≤N orbs)
        body.addView(makeSubDivider(p))
        body.addView(makeSubLabel(s(R.string.elem_burst_label), p))
        val burstMask = (byId["elem_burst_shield"]?.paramElementMask ?: 0) and 0x3F
        fun saveBurst(mask: Int, orbs: Int) {
            if (mask == 0) ActiveStrategyStore.removeChip("elem_burst_shield")
            else {
                ActiveStrategyStore.removeChip("zero_combo")
                val names = (0..5).filter { (mask and (1 shl it)) != 0 }.joinToString("") { LocaleHelper.elementLabel(lctx, it) }
                onUpsertWaveChip(WaveShieldChip("elem_burst_shield", s(R.string.elem_burst_fmt, names, orbs), ShieldCategory.COUNT_AND_ELEMENT, paramInt = orbs, paramElementMask = mask))
            }
        }
        val bRow = hRow(bottomMarginDp = if (burstMask != 0) 4 else 3)
        for (e in 0..5) {
            val bit = 1 shl e
            bRow.addView(makeElementBtn(e, (burstMask and bit) != 0, p, weight = 1f, marginEndDp = if (e == 5) 0 else 3, aiHighlighted = isAi("elem_burst_shield")) {
                saveBurst(burstMask xor bit, burstOrbsVal)
            })
        }
        body.addView(bRow)
        if (burstMask != 0) {
            body.addView(makeStepperRow("≥ $burstOrbsVal ${s(R.string.unit_orbs)}", p, {
                burstOrbsVal = (burstOrbsVal - 1).coerceIn(3, 30); saveBurst(burstMask, burstOrbsVal)
            }, {
                burstOrbsVal = (burstOrbsVal + 1).coerceIn(3, 30); saveBurst(burstMask, burstOrbsVal)
            }))
        }

        body.addView(makeSubLabel(s(R.string.elem_max_orbs_label), p))
        val maxOrbsMask = (byId["max_element_orbs"]?.paramElementMask ?: 0) and 0x3F
        fun saveMaxElemOrbs(mask: Int, maxOrbs: Int) {
            if (mask == 0) ActiveStrategyStore.removeChip("max_element_orbs")
            else {
                val names = (0..5).filter { (mask and (1 shl it)) != 0 }.joinToString("") { LocaleHelper.elementLabel(lctx, it) }
                onUpsertWaveChip(WaveShieldChip("max_element_orbs", s(R.string.elem_max_orbs_fmt, names, maxOrbs), ShieldCategory.COUNT_AND_ELEMENT, paramInt = maxOrbs, paramElementMask = mask))
            }
        }
        val mxRow = hRow(bottomMarginDp = if (maxOrbsMask != 0) 4 else 2)
        for (e in 0..5) {
            val bit = 1 shl e
            mxRow.addView(makeElementBtn(e, (maxOrbsMask and bit) != 0, p, weight = 1f, marginEndDp = if (e == 5) 0 else 3, aiHighlighted = isAi("max_element_orbs")) {
                saveMaxElemOrbs(maxOrbsMask xor bit, maxElemOrbsVal)
            })
        }
        body.addView(mxRow)
        if (maxOrbsMask != 0) {
            body.addView(makeStepperRow("≤ $maxElemOrbsVal ${s(R.string.unit_orbs)}", p, {
                maxElemOrbsVal = (maxElemOrbsVal - 1).coerceIn(0, 30); saveMaxElemOrbs(maxOrbsMask, maxElemOrbsVal)
            }, {
                maxElemOrbsVal = (maxElemOrbsVal + 1).coerceIn(0, 30); saveMaxElemOrbs(maxOrbsMask, maxElemOrbsVal)
            }))
        }

        // Sub-group C: Attribute Limits (Anti-1st / Forbid All / Clear All 1st / Keep ≥1 / Unmatchable)
        body.addView(makeSubDivider(p))
        body.addView(makeSubLabel(s(R.string.elem_forbid_label), p))
        fun fmtLimTab(baseLbl: String, mask: Int): String {
            val cnt = Integer.bitCount(mask and 0x3F)
            return if (cnt > 0) "$baseLbl($cnt)" else baseLbl
        }
        val limTabs1 = hRow(bottomMarginDp = 3)
        listOf(
            Triple(0, fmtLimTab(s(R.string.elem_limit_anti), antiMask), antiMask != 0 && isAi("anti_first_wave")),
            Triple(1, fmtLimTab(s(R.string.elem_limit_forbid), forbidMask), forbidMask != 0 && isAi("forbid_all")),
            Triple(2, fmtLimTab(s(R.string.elem_limit_clear_all), clearMask), clearMask != 0 && isAi("clear_all_element"))
        ).forEachIndexed { idx, (modeId, lbl, modeAi) ->
            limTabs1.addView(makeToggle(lbl, elemLimitMode == modeId, p, weight = 1f, marginEndDp = if (idx == 2) 0 else 3, aiHighlighted = modeAi) {
                elemLimitMode = modeId; rebuildContent(preserveScroll = true)
            })
        }
        body.addView(limTabs1)
        val limTabs2 = hRow(bottomMarginDp = 3)
        listOf(
            Triple(3, fmtLimTab(s(R.string.elem_limit_keep_one), keepOneMask), keepOneMask != 0 && isAi("keep_element_at_least_one")),
            Triple(4, fmtLimTab(s(R.string.elem_limit_unmatchable), unmatchMask), unmatchMask != 0 && isAi("unmatchable_elements"))
        ).forEachIndexed { idx, (modeId, lbl, modeAi) ->
            limTabs2.addView(makeToggle(lbl, elemLimitMode == modeId, p, weight = 1f, marginEndDp = if (idx == 1) 0 else 3, aiHighlighted = modeAi) {
                elemLimitMode = modeId; rebuildContent(preserveScroll = true)
            })
        }
        body.addView(limTabs2)
        val curLimMask = when (elemLimitMode) {
            0 -> antiMask; 1 -> forbidMask; 2 -> clearMask; 3 -> keepOneMask; else -> unmatchMask
        }
        val curLimAi = when (elemLimitMode) {
            0 -> isAi("anti_first_wave")
            1 -> isAi("forbid_all")
            2 -> isAi("clear_all_element")
            3 -> isAi("keep_element_at_least_one")
            else -> isAi("unmatchable_elements")
        }
        val limRow = hRow(bottomMarginDp = 4)
        for (e in 0..5) {
            val bit = 1 shl e
            limRow.addView(makeElementBtn(e, (curLimMask and bit) != 0, p, weight = 1f, marginEndDp = if (e == 5) 0 else 3, aiHighlighted = curLimAi) {
                val nxt = curLimMask xor bit
                val on = (nxt and bit) != 0
                when (elemLimitMode) {
                    0 -> {
                        writeLimit("anti_first_wave", s(R.string.elem_limit_anti), nxt)
                        if (on) {
                            if ((forbidMask and bit) != 0) writeLimit("forbid_all", s(R.string.elem_limit_forbid), forbidMask and bit.inv())
                            if ((clearMask and bit) != 0) writeLimit("clear_all_element", s(R.string.elem_limit_clear_all), clearMask and bit.inv())
                        }
                    }
                    1 -> {
                        writeLimit("forbid_all", s(R.string.elem_limit_forbid), nxt)
                        if (on) {
                            if ((antiMask and bit) != 0) writeLimit("anti_first_wave", s(R.string.elem_limit_anti), antiMask and bit.inv())
                            if ((clearMask and bit) != 0) writeLimit("clear_all_element", s(R.string.elem_limit_clear_all), clearMask and bit.inv())
                            if ((effReq and bit) != 0) writeReq(effReq and bit.inv(), effEnch and bit.inv())
                        }
                    }
                    2 -> {
                        writeLimit("clear_all_element", s(R.string.elem_limit_clear_all), nxt)
                        if (on) {
                            if ((antiMask and bit) != 0) writeLimit("anti_first_wave", s(R.string.elem_limit_anti), antiMask and bit.inv())
                            if ((forbidMask and bit) != 0) writeLimit("forbid_all", s(R.string.elem_limit_forbid), forbidMask and bit.inv())
                            if ((keepOneMask and bit) != 0) writeLimit("keep_element_at_least_one", s(R.string.elem_limit_keep_one), keepOneMask and bit.inv())
                        }
                    }
                    3 -> {
                        writeLimit("keep_element_at_least_one", s(R.string.elem_limit_keep_one), nxt)
                        if (on && (clearMask and bit) != 0) {
                            writeLimit("clear_all_element", s(R.string.elem_limit_clear_all), clearMask and bit.inv())
                        }
                    }
                    else -> writeLimit("unmatchable_elements", s(R.string.elem_limit_unmatchable), nxt)
                }
            })
        }
        body.addView(limRow)

        // Sub-group D: Orb Count & Special Runestones
        body.addView(makeSubDivider(p))
        body.addView(makeSubLabel(s(R.string.elem_count_label), p))
        val cntRow1 = hRow(bottomMarginDp = 4)
        cntRow1.addView(makeChip("−", padH = 6) {
            digitalOrbsVal = (digitalOrbsVal - 1).coerceIn(6, 30)
            ActiveStrategyStore.removeChip("first_wave_full_clear"); ActiveStrategyStore.removeChip("zero_combo")
            onUpsertWaveChip(WaveShieldChip("digital_orb_count", s(R.string.shield_digital_orbs_fmt, digitalOrbsVal), ShieldCategory.COUNT_AND_ELEMENT, paramInt = digitalOrbsVal))
        }.also { styleChip(it, p.chipOffBg, p.onSurface, p.chipOffStroke) })
        cntRow1.addView(makeToggle(s(R.string.shield_digital_orbs_fmt, digitalOrbsVal), "digital_orb_count" in activeIds, p, weight = 1f, aiHighlighted = isAi("digital_orb_count")) {
            if ("digital_orb_count" in activeIds) ActiveStrategyStore.removeChip("digital_orb_count")
            else {
                ActiveStrategyStore.removeChip("first_wave_full_clear"); ActiveStrategyStore.removeChip("zero_combo")
                onUpsertWaveChip(WaveShieldChip("digital_orb_count", s(R.string.shield_digital_orbs_fmt, digitalOrbsVal), ShieldCategory.COUNT_AND_ELEMENT, paramInt = digitalOrbsVal))
            }
        })
        cntRow1.addView(makeChip("+", padH = 6) {
            digitalOrbsVal = (digitalOrbsVal + 1).coerceIn(6, 30)
            ActiveStrategyStore.removeChip("first_wave_full_clear"); ActiveStrategyStore.removeChip("zero_combo")
            onUpsertWaveChip(WaveShieldChip("digital_orb_count", s(R.string.shield_digital_orbs_fmt, digitalOrbsVal), ShieldCategory.COUNT_AND_ELEMENT, paramInt = digitalOrbsVal))
        }.also { styleChip(it, p.chipOffBg, p.onSurface, p.chipOffStroke) })
        cntRow1.addView(makeToggle(s(R.string.shield_full_clear), "first_wave_full_clear" in activeIds, p, weight = 1f, marginEndDp = 0, aiHighlighted = isAi("first_wave_full_clear")) {
            if ("first_wave_full_clear" in activeIds) ActiveStrategyStore.removeChip("first_wave_full_clear")
            else {
                ActiveStrategyStore.removeChip("digital_orb_count"); ActiveStrategyStore.removeChip("zero_combo")
                onUpsertWaveChip(WaveShieldChip("first_wave_full_clear", s(R.string.shield_full_clear), ShieldCategory.COUNT_AND_ELEMENT))
            }
        })
        body.addView(cntRow1)

        val spRow1 = hRow(bottomMarginDp = 4)
        spRow1.addView(makeToggle(s(R.string.shield_any_enchanted_orb), "any_enchanted_orb_shield" in activeIds, p, weight = 1f, aiHighlighted = isAi("any_enchanted_orb_shield")) {
            onToggleWaveChip(WaveShieldChip("any_enchanted_orb_shield", s(R.string.shield_any_enchanted_orb), ShieldCategory.COUNT_AND_ELEMENT))
        })
        spRow1.addView(makeToggle(s(R.string.shield_race_orb), "race_orb_shield" in activeIds, p, weight = 1f, aiHighlighted = isAi("race_orb_shield")) {
            onToggleWaveChip(WaveShieldChip("race_orb_shield", s(R.string.shield_race_orb), ShieldCategory.COUNT_AND_ELEMENT))
        })
        spRow1.addView(makeToggle(s(R.string.shield_char_orb_first), "char_orb_first_wave" in activeIds, p, weight = 1f, marginEndDp = 0, aiHighlighted = isAi("char_orb_first_wave")) {
            onToggleWaveChip(WaveShieldChip("char_orb_first_wave", s(R.string.shield_char_orb_first), ShieldCategory.COUNT_AND_ELEMENT))
        })
        body.addView(spRow1)

        val spRow2 = hRow(bottomMarginDp = 4)
        spRow2.addView(makeToggle(s(R.string.shield_starting_buoy), "starting_buoy_shield" in activeIds, p, weight = 1f, aiHighlighted = isAi("starting_buoy_shield")) {
            onToggleWaveChip(WaveShieldChip("starting_buoy_shield", s(R.string.shield_starting_buoy), ShieldCategory.COUNT_AND_ELEMENT))
        })
        spRow2.addView(makeToggle(s(R.string.shield_forbid_weakened), "forbid_weakened_orb" in activeIds, p, weight = 1f, aiHighlighted = isAi("forbid_weakened_orb")) {
            onToggleWaveChip(WaveShieldChip("forbid_weakened_orb", s(R.string.shield_forbid_weakened), ShieldCategory.COUNT_AND_ELEMENT))
        })
        spRow2.addView(makeToggle(s(R.string.shield_luminous_orb), "luminous_orb_shield" in activeIds, p, weight = 1f, marginEndDp = 0, aiHighlighted = isAi("luminous_orb_shield")) {
            onToggleWaveChip(WaveShieldChip("luminous_orb_shield", s(R.string.shield_luminous_orb), ShieldCategory.COUNT_AND_ELEMENT))
        })
        body.addView(spRow2)

        val spRow3 = hRow(bottomMarginDp = 4)
        spRow3.addView(makeToggle(s(R.string.shield_forbid_race_orb), "forbid_race_orb_shield" in activeIds, p, weight = 1f, aiHighlighted = isAi("forbid_race_orb_shield")) {
            if ("forbid_race_orb_shield" in activeIds) ActiveStrategyStore.removeChip("forbid_race_orb_shield")
            else onUpsertWaveChip(WaveShieldChip("forbid_race_orb_shield", s(R.string.shield_forbid_race_orb), ShieldCategory.COUNT_AND_ELEMENT, paramInt = RaceType.GOD.bitMask))
        })
        spRow3.addView(makeToggle(s(R.string.shield_exact_elem_orbs), "exact_elem_orbs_shield" in activeIds, p, weight = 1f, aiHighlighted = isAi("exact_elem_orbs_shield")) {
            if ("exact_elem_orbs_shield" in activeIds) ActiveStrategyStore.removeChip("exact_elem_orbs_shield")
            else {
                val defM = (1 shl Element.WATER.code) or (1 shl Element.FIRE.code)
                onUpsertWaveChip(WaveShieldChip("exact_elem_orbs_shield", s(R.string.shield_exact_elem_orbs), ShieldCategory.COUNT_AND_ELEMENT, paramInt = exactMultiOrbsVal, paramElementMask = defM))
            }
        })
        spRow3.addView(makeToggle(s(R.string.shield_temp_balance), "temp_balance_shield" in activeIds, p, weight = 1f, marginEndDp = 0, aiHighlighted = isAi("temp_balance_shield")) {
            if ("temp_balance_shield" in activeIds) ActiveStrategyStore.removeChip("temp_balance_shield")
            else onUpsertWaveChip(
                WaveShieldChip(
                    "temp_balance_shield", s(R.string.shield_temp_balance), ShieldCategory.COUNT_AND_ELEMENT,
                    paramInt = tempDeltaVal,
                    paramElementMask = (tempUpElem and 0x0F) or ((tempDownElem and 0x0F) shl 4)
                )
            )
        })
        body.addView(spRow3)

        if ("forbid_race_orb_shield" in activeIds) {
            val curAvoidMask = (byId["forbid_race_orb_shield"]?.paramInt ?: 0) and 0x7F
            body.addView(makeSubLabel(s(R.string.forbid_race_select_label), p))
            val avoidRaceRow = hRow(bottomMarginDp = 4)
            RaceType.ALL_RACES.forEachIndexed { idx, race ->
                val sel = (curAvoidMask and race.bitMask) != 0
                avoidRaceRow.addView(
                    makeChip(
                        LocaleHelper.raceShortLabel(lctx, race),
                        padH = 2,
                        weight = 1f,
                        marginEndDp = if (idx == RaceType.ALL_RACES.lastIndex) 0 else 3
                    ) {
                        val nextMask = curAvoidMask xor race.bitMask
                        if (nextMask == 0) ActiveStrategyStore.removeChip("forbid_race_orb_shield")
                        else onUpsertWaveChip(WaveShieldChip("forbid_race_orb_shield", s(R.string.shield_forbid_race_orb), ShieldCategory.COUNT_AND_ELEMENT, paramInt = nextMask))
                    }.also {
                        if (sel) styleChip(it, ACCENT_CRIMSON, Color.WHITE, ACCENT_CRIMSON)
                        else styleChip(it, p.chipOffBg, p.chipOffText, p.chipOffStroke)
                    }
                )
            }
            body.addView(avoidRaceRow)
        }
        if ("exact_elem_orbs_shield" in activeIds) {
            val curExMask = (byId["exact_elem_orbs_shield"]?.paramElementMask ?: 0) and 0x3F
            fun saveExMulti(mask: Int, n: Int) {
                if (mask == 0) ActiveStrategyStore.removeChip("exact_elem_orbs_shield")
                else {
                    val names = (0..5).filter { (mask and (1 shl it)) != 0 }.joinToString("") { LocaleHelper.elementLabel(lctx, it) }
                    onUpsertWaveChip(WaveShieldChip("exact_elem_orbs_shield", s(R.string.exact_elem_orbs_fmt, names, n), ShieldCategory.COUNT_AND_ELEMENT, paramInt = n, paramElementMask = mask))
                }
            }
            body.addView(makeSubLabel(s(R.string.exact_elem_orbs_label), p))
            val exElRow = hRow(bottomMarginDp = 3)
            for (e in 0..5) {
                val bit = 1 shl e
                exElRow.addView(makeElementBtn(e, (curExMask and bit) != 0, p, weight = 1f, marginEndDp = if (e == 5) 0 else 3, aiHighlighted = isAi("exact_elem_orbs_shield")) {
                    saveExMulti(curExMask xor bit, exactMultiOrbsVal)
                })
            }
            body.addView(exElRow)
            body.addView(makeStepperRow("= $exactMultiOrbsVal ${s(R.string.unit_orbs)}", p, {
                exactMultiOrbsVal = (exactMultiOrbsVal - 1).coerceIn(3, 15); saveExMulti(curExMask, exactMultiOrbsVal)
            }, {
                exactMultiOrbsVal = (exactMultiOrbsVal + 1).coerceIn(3, 15); saveExMulti(curExMask, exactMultiOrbsVal)
            }))
        }
        if ("temp_balance_shield" in activeIds) {
            fun saveTempOv(up: Int, down: Int, delta: Int) {
                val dStr = if (delta >= 0) "+$delta" else "$delta"
                onUpsertWaveChip(
                    WaveShieldChip(
                        "temp_balance_shield",
                        s(R.string.temp_balance_fmt, LocaleHelper.elementLabel(lctx, up), LocaleHelper.elementLabel(lctx, down), dStr),
                        ShieldCategory.COUNT_AND_ELEMENT,
                        paramInt = delta.coerceIn(-10, 10),
                        paramElementMask = (up and 0x0F) or ((down and 0x0F) shl 4)
                    )
                )
            }
            body.addView(makeSubLabel(s(R.string.temp_balance_up_label), p))
            val upRow = hRow(bottomMarginDp = 3)
            for (e in 0..5) {
                upRow.addView(makeElementBtn(e, tempUpElem == e, p, weight = 1f, marginEndDp = if (e == 5) 0 else 3) {
                    tempUpElem = e; saveTempOv(e, tempDownElem, tempDeltaVal)
                })
            }
            body.addView(upRow)
            body.addView(makeSubLabel(s(R.string.temp_balance_down_label), p))
            val dnRow = hRow(bottomMarginDp = 3)
            for (e in 0..5) {
                dnRow.addView(makeElementBtn(e, tempDownElem == e, p, weight = 1f, marginEndDp = if (e == 5) 0 else 3) {
                    tempDownElem = e; saveTempOv(tempUpElem, e, tempDeltaVal)
                })
            }
            body.addView(dnRow)
            body.addView(makeStepperRow(if (tempDeltaVal >= 0) "Δ +$tempDeltaVal" else "Δ $tempDeltaVal", p, {
                tempDeltaVal = (tempDeltaVal - 1).coerceIn(-10, 10); saveTempOv(tempUpElem, tempDownElem, tempDeltaVal)
            }, {
                tempDeltaVal = (tempDeltaVal + 1).coerceIn(-10, 10); saveTempOv(tempUpElem, tempDownElem, tempDeltaVal)
            }))
        }

        if ("race_orb_shield" in activeIds) {
            val curRaceMask = (byId["race_orb_shield"]?.paramInt ?: 0) and 0x7F
            body.addView(makeSubLabel(s(R.string.race_select_label), p))
            val raceRow = hRow(bottomMarginDp = 4)
            raceRow.addView(makeToggle(s(R.string.race_any), curRaceMask == 0, p, weight = 1.25f, marginEndDp = 3) {
                onUpsertWaveChip(WaveShieldChip("race_orb_shield", s(R.string.shield_race_orb), ShieldCategory.COUNT_AND_ELEMENT, paramInt = 0))
            })
            RaceType.ALL_RACES.forEachIndexed { idx, race ->
                val sel = (curRaceMask and race.bitMask) != 0
                raceRow.addView(
                    makeChip(
                        LocaleHelper.raceShortLabel(lctx, race),
                        padH = 2,
                        weight = 1f,
                        marginEndDp = if (idx == RaceType.ALL_RACES.lastIndex) 0 else 3
                    ) {
                        val nextMask = curRaceMask xor race.bitMask
                        onUpsertWaveChip(
                            WaveShieldChip("race_orb_shield", s(R.string.shield_race_orb), ShieldCategory.COUNT_AND_ELEMENT, paramInt = nextMask)
                        )
                    }.also {
                        if (sel) styleChip(it, ACCENT_PURPLE, Color.WHITE, ACCENT_PURPLE)
                        else styleChip(it, p.chipOffBg, p.chipOffText, p.chipOffStroke)
                    }
                )
            }
            body.addView(raceRow)
        }

        // Sub-group E: Enhanced 6x5 Per-Element Rules Matrix (2-Way Synced + Inline 17-Shape & Condition Panels)
        body.addView(makeSubDivider(p))
        val customMatrixCnt = (0..5).count { e ->
            composedCfg.elementRules.getOrElse(e) { ElementRule() } != ElementRule()
        }
        val matrixHdrRow = hRow(bottomMarginDp = 3)
        matrixHdrRow.addView(TextView(context).apply {
            text = s(R.string.section_elem_matrix)
            textSize = 9.5f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(p.onSurfaceVariant)
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
        })
        matrixHdrRow.addView(makeChip(s(R.string.btn_reset_matrix), padH = 6, marginEndDp = 0) {
            if (customMatrixCnt > 0) {
                expandedShapeElemIdx = null
                expandedCondElemIdx = null
                listOf("anti_first_wave", "forbid_all", "keep_element_at_least_one", "clear_all_element", "max_element_orbs", "elem_burst_shield").forEach {
                    ActiveStrategyStore.removeChip(it)
                }
                onUpdateActivePresetConfig { cur -> cur.copy(elementRules = List(6) { ElementRule() }) }
            }
        }.also {
            it.textSize = 9f
            it.alpha = if (customMatrixCnt > 0) 1f else 0.48f
            styleChip(it, p.chipOffBg, if (customMatrixCnt > 0) p.primary else p.onSurfaceVariant, p.outline)
        })
        body.addView(matrixHdrRow)

        val hdrRow = hRow(bottomMarginDp = 3)
        listOf(
            s(R.string.col_hdr_elem) to 0.62f, s(R.string.col_hdr_shape) to 1.05f,
            s(R.string.col_hdr_priority) to 0.92f, s(R.string.col_hdr_timing) to 0.92f, s(R.string.col_hdr_cond) to 0.98f
        ).forEach { (title, w) ->
            hdrRow.addView(TextView(context).apply {
                text = title; textSize = 9f; typeface = Typeface.DEFAULT_BOLD; gravity = Gravity.CENTER
                setTextColor(p.onSurfaceVariant)
                layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, w)
            })
        }
        body.addView(hdrRow)

        val shapeOrder = listOf(
            TargetShape.ANY, TargetShape.SPLIT_3, TargetShape.COUNT_2, TargetShape.COUNT_4,
            TargetShape.COUNT_5, TargetShape.COUNT_6, TargetShape.COUNT_7, TargetShape.COUNT_8,
            TargetShape.COUNT_9, TargetShape.ROW, TargetShape.COLUMN, TargetShape.CROSS,
            TargetShape.L_SHAPE, TargetShape.T_SHAPE, TargetShape.SQUARE_2X2, TargetShape.SQUARE_3X3,
            TargetShape.CLEAR_ALL
        )
        for (e in 0..5) {
            val baseEr = cfg.elementRules.getOrElse(e) { ElementRule() }
            val effEr = composedCfg.elementRules.getOrElse(e) { baseEr }
            val dispShape = if (effEr.clearAllFirstWave) TargetShape.CLEAR_ALL else effEr.targetShape
            val dispTiming = if (effEr.timing == MatchTiming.ANY && (composedCfg.requiredFirstWaveElementsMask and (1 shl e)) != 0) {
                MatchTiming.MUST_FIRST_WAVE
            } else {
                effEr.timing
            }
            val condParts = buildList {
                if (effEr.minMatchCount != 3) add(s(R.string.min_match_fmt, effEr.minMatchCount))
                when {
                    effEr.exactFirstWaveOrbs >= 0 -> add("=${effEr.exactFirstWaveOrbs}")
                    effEr.maxTotalOrbs >= 0 -> add("≤${effEr.maxTotalOrbs}")
                    effEr.minTotalOrbs > 0 || effEr.minFirstWaveOrbs > 0 -> add("≥${maxOf(effEr.minTotalOrbs, effEr.minFirstWaveOrbs)}")
                }
                if (effEr.minFirstWaveCombos > 0) add("≥${effEr.minFirstWaveCombos}组")
                if (effEr.requireEnchanted) add("+")
                if (effEr.requireRace) add("族")
            }
            val condSummary = if (condParts.isEmpty()) s(R.string.min_match_fmt, 3) else condParts.joinToString("·")
            val hasCustomCond = condParts.isNotEmpty()
            val shapeAi = dispShape != (if (baseEr.clearAllFirstWave) TargetShape.CLEAR_ALL else baseEr.targetShape)
            val prioAi = effEr.priority != baseEr.priority
            val timingAi = dispTiming != baseEr.timing
            val condAi = effEr.minTotalOrbs != baseEr.minTotalOrbs || effEr.maxTotalOrbs != baseEr.maxTotalOrbs ||
                effEr.requireEnchanted != baseEr.requireEnchanted
            val isShapeOpen = expandedShapeElemIdx == e
            val isCondOpen = expandedCondElemIdx == e
            val row = hRow(bottomMarginDp = if (e == 5 && !isShapeOpen && !isCondOpen) 0 else 3)
            row.addView(makeElementBtn(e, true, p, weight = 0.62f, marginEndDp = 3) {})
            row.addView(makeToggle(LocaleHelper.targetShapeLabel(lctx, dispShape), dispShape != TargetShape.ANY || isShapeOpen, p, weight = 1.05f, marginEndDp = 3, aiHighlighted = shapeAi) {
                expandedCondElemIdx = null
                expandedShapeElemIdx = if (isShapeOpen) null else e
                rebuildContent(preserveScroll = true)
            })
            row.addView(makeToggle(LocaleHelper.elementPriorityLabel(lctx, effEr.priority), effEr.priority != ElementPriority.NORMAL, p, weight = 0.92f, marginEndDp = 3, aiHighlighted = prioAi) {
                val nxt = when (effEr.priority) {
                    ElementPriority.NORMAL -> ElementPriority.HIGH
                    ElementPriority.HIGH -> ElementPriority.KEEP_AT_LEAST_ONE
                    ElementPriority.KEEP_AT_LEAST_ONE -> ElementPriority.RESERVE
                    ElementPriority.RESERVE -> ElementPriority.NORMAL
                }
                if (nxt != ElementPriority.KEEP_AT_LEAST_ONE) ActiveStrategyStore.removeElementFromChip("keep_element_at_least_one", e)
                if (nxt != ElementPriority.HIGH) ActiveStrategyStore.removeElementFromChip("elem_burst_shield", e)
                onUpdateActivePresetConfig { cur ->
                    cur.copy(elementRules = cur.elementRules.toMutableList().also { it[e] = baseEr.copy(priority = nxt) })
                }
            })
            row.addView(makeToggle(LocaleHelper.matchTimingLabel(lctx, dispTiming), dispTiming != MatchTiming.ANY, p, weight = 0.92f, marginEndDp = 3, aiHighlighted = timingAi) {
                val nxt = when (dispTiming) {
                    MatchTiming.ANY -> MatchTiming.MUST_FIRST_WAVE
                    MatchTiming.MUST_FIRST_WAVE -> MatchTiming.FORBID_FIRST_WAVE_ALLOW_CASCADE
                    MatchTiming.FORBID_FIRST_WAVE_ALLOW_CASCADE -> MatchTiming.FORBID_ALL
                    MatchTiming.FORBID_ALL -> MatchTiming.ANY
                }
                ActiveStrategyStore.removeElementFromChip("anti_first_wave", e)
                ActiveStrategyStore.removeElementFromChip("forbid_all", e)
                onUpdateActivePresetConfig { cur ->
                    cur.copy(elementRules = cur.elementRules.toMutableList().also { it[e] = baseEr.copy(timing = nxt) })
                }
            })
            row.addView(makeToggle("$condSummary▾", hasCustomCond || isCondOpen, p, weight = 0.98f, marginEndDp = 0, aiHighlighted = condAi) {
                expandedShapeElemIdx = null
                expandedCondElemIdx = if (isCondOpen) null else e
                rebuildContent(preserveScroll = true)
            })
            body.addView(row)

            // Inline 17-Shape Picker expanded directly under the clicked row (NO dialog!)
            if (isShapeOpen) {
                val pickerBox = LinearLayout(context).apply {
                    orientation = LinearLayout.VERTICAL
                    val boxBg = if (p.isDark) Color.rgb(26, 31, 40) else Color.rgb(245, 248, 252)
                    background = roundedBg(boxBg, dp(8).toFloat(), LocaleHelper.elementBadgeArgb(e))
                    setPadding(dp(5), dp(5), dp(5), dp(5))
                    layoutParams = LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.MATCH_PARENT,
                        LinearLayout.LayoutParams.WRAP_CONTENT
                    ).apply { bottomMargin = if (e == 5) 0 else dp(4) }
                }
                val rows4 = shapeOrder.chunked(4)
                rows4.forEachIndexed { rIdx, rowShapes ->
                    val shRow = hRow(bottomMarginDp = if (rIdx == rows4.lastIndex) 0 else 3)
                    rowShapes.forEachIndexed { cIdx, sh ->
                        shRow.addView(makeToggle(LocaleHelper.targetShapeLabel(lctx, sh), sh == dispShape, p, weight = 1f, marginEndDp = if (cIdx == rowShapes.lastIndex) 0 else 3) {
                            if (sh != TargetShape.CLEAR_ALL) ActiveStrategyStore.removeElementFromChip("clear_all_element", e)
                            expandedShapeElemIdx = null
                            onUpdateActivePresetConfig { cur ->
                                cur.copy(
                                    elementRules = cur.elementRules.toMutableList().also {
                                        it[e] = baseEr.copy(targetShape = sh, clearAllFirstWave = sh == TargetShape.CLEAR_ALL)
                                    }
                                )
                            }
                        })
                    }
                    if (rowShapes.size < 4) {
                        repeat(4 - rowShapes.size) {
                            shRow.addView(View(context).apply { layoutParams = LinearLayout.LayoutParams(0, dp(1), 1f) })
                        }
                    }
                    pickerBox.addView(shRow)
                }
                body.addView(pickerBox)
            }

            // Inline Advanced Condition Micro-Panel (NO dialog!)
            if (isCondOpen) {
                val curThreshMode = when {
                    effEr.exactFirstWaveOrbs >= 0 -> 2
                    effEr.maxTotalOrbs >= 0 -> 3
                    effEr.minTotalOrbs > 0 || effEr.minFirstWaveOrbs > 0 -> 1
                    else -> 0
                }
                val curThreshNum = when (curThreshMode) {
                    1 -> maxOf(effEr.minTotalOrbs, effEr.minFirstWaveOrbs).coerceIn(1, 30)
                    2 -> effEr.exactFirstWaveOrbs.coerceIn(1, 30)
                    3 -> effEr.maxTotalOrbs.coerceIn(0, 30)
                    else -> 6
                }
                fun commitRule(updated: ElementRule) {
                    onUpdateActivePresetConfig { cur ->
                        cur.copy(elementRules = cur.elementRules.toMutableList().also { it[e] = updated })
                    }
                }
                val condBox = LinearLayout(context).apply {
                    orientation = LinearLayout.VERTICAL
                    val boxBg = if (p.isDark) Color.rgb(26, 31, 40) else Color.rgb(245, 248, 252)
                    background = roundedBg(boxBg, dp(8).toFloat(), LocaleHelper.elementBadgeArgb(e))
                    setPadding(dp(6), dp(5), dp(6), dp(6))
                    layoutParams = LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.MATCH_PARENT,
                        LinearLayout.LayoutParams.WRAP_CONTENT
                    ).apply { bottomMargin = if (e == 5) 0 else dp(4) }
                }
                condBox.addView(makeSubLabel(s(R.string.matrix_cond_title, LocaleHelper.elementLabel(lctx, e)), p))
                val mmRow = hRow(bottomMarginDp = 3)
                for (m in 1..5) {
                    mmRow.addView(makeToggle(s(R.string.min_match_fmt, m), effEr.minMatchCount == m, p, weight = 1f, marginEndDp = if (m == 5) 0 else 3) {
                        commitRule(baseEr.copy(minMatchCount = m))
                    })
                }
                condBox.addView(mmRow)

                val thRow = hRow(bottomMarginDp = if (curThreshMode != 0) 3 else 3)
                listOf(
                    0 to s(R.string.matrix_cond_any),
                    1 to s(R.string.matrix_cond_min_orbs_fmt, curThreshNum),
                    2 to s(R.string.matrix_cond_exact_orbs_fmt, curThreshNum),
                    3 to s(R.string.matrix_cond_max_orbs_fmt, curThreshNum)
                ).forEachIndexed { idx, (modeIdx, mLbl) ->
                    thRow.addView(makeToggle(mLbl, curThreshMode == modeIdx, p, weight = 1f, marginEndDp = if (idx == 3) 0 else 3) {
                        ActiveStrategyStore.removeElementFromChip("elem_burst_shield", e)
                        ActiveStrategyStore.removeElementFromChip("max_element_orbs", e)
                        val n = curThreshNum.coerceIn(if (modeIdx == 3) 0 else 1, 30)
                        commitRule(
                            baseEr.copy(
                                minFirstWaveOrbs = if (modeIdx == 1) n.coerceAtMost(15) else 0,
                                minTotalOrbs = if (modeIdx == 1) n else 0,
                                exactFirstWaveOrbs = if (modeIdx == 2) n else -1,
                                maxTotalOrbs = if (modeIdx == 3) n else -1
                            )
                        )
                    })
                }
                condBox.addView(thRow)
                if (curThreshMode != 0) {
                    condBox.addView(makeStepperRow("$curThreshNum ${s(R.string.unit_orbs)}", p, {
                        val nextN = (curThreshNum - 1).coerceIn(if (curThreshMode == 3) 0 else 1, 30)
                        ActiveStrategyStore.removeElementFromChip("elem_burst_shield", e)
                        ActiveStrategyStore.removeElementFromChip("max_element_orbs", e)
                        commitRule(
                            baseEr.copy(
                                minFirstWaveOrbs = if (curThreshMode == 1) nextN.coerceAtMost(15) else 0,
                                minTotalOrbs = if (curThreshMode == 1) nextN else 0,
                                exactFirstWaveOrbs = if (curThreshMode == 2) nextN else -1,
                                maxTotalOrbs = if (curThreshMode == 3) nextN else -1
                            )
                        )
                    }, {
                        val nextN = (curThreshNum + 1).coerceIn(1, 30)
                        ActiveStrategyStore.removeElementFromChip("elem_burst_shield", e)
                        ActiveStrategyStore.removeElementFromChip("max_element_orbs", e)
                        commitRule(
                            baseEr.copy(
                                minFirstWaveOrbs = if (curThreshMode == 1) nextN.coerceAtMost(15) else 0,
                                minTotalOrbs = if (curThreshMode == 1) nextN else 0,
                                exactFirstWaveOrbs = if (curThreshMode == 2) nextN else -1,
                                maxTotalOrbs = if (curThreshMode == 3) nextN else -1
                            )
                        )
                    }))
                }

                val grpRow = hRow(bottomMarginDp = 3)
                for (g in 0..4) {
                    val gLbl = if (g == 0) s(R.string.matrix_cond_any) else s(R.string.matrix_cond_groups_fmt, g)
                    grpRow.addView(makeToggle(gLbl, baseEr.minFirstWaveCombos == g, p, weight = 1f, marginEndDp = if (g == 4) 0 else 3) {
                        commitRule(baseEr.copy(minFirstWaveCombos = g))
                    })
                }
                condBox.addView(grpRow)

                val spCondRow = hRow(bottomMarginDp = 0)
                spCondRow.addView(makeToggle(s(R.string.matrix_cond_req_ench), effEr.requireEnchanted, p, weight = 1f) {
                    commitRule(baseEr.copy(requireEnchanted = !effEr.requireEnchanted))
                })
                spCondRow.addView(makeToggle(s(R.string.matrix_cond_req_race), effEr.requireRace, p, weight = 1f, marginEndDp = 0) {
                    commitRule(baseEr.copy(requireRace = !effEr.requireRace))
                })
                condBox.addView(spCondRow)
                body.addView(condBox)
            }
        }
    }

    private fun buildPuzzleAndShapeCardBody(
        body: LinearLayout,
        cfg: RuleConfig,
        byId: Map<String, WaveShieldChip>,
        activeIds: Set<String>,
        p: OverlayPalette
    ) {
        // Sub-group A: Puzzle Shield
        body.addView(makeSubLabel(s(R.string.puzzle_mode_label), p))
        val pChip = byId["puzzle_shield"]
        val pMode = when {
            pChip != null -> if ((pChip.paramInt and 1) != 0) 2 else 1
            "strict_puzzle" in activeIds || "enchanted_puzzle" in activeIds -> 2
            "loose_puzzle" in activeIds -> 1
            else -> 0
        }
        val pEnch = if (pChip != null) (pChip.paramInt and 2) != 0 else ("enchanted_puzzle" in activeIds)
        val pElemEnc = if (pChip != null) (pChip.paramInt ushr 2) and 0x0F else 0
        val pElem = if (pElemEnc in 1..6) pElemEnc - 1 else -1
        val pShape = if (pChip != null) (pChip.paramInt ushr 8) and 0x0F else 0
        val pRaceMask = (pChip?.paramElementMask ?: 0) and 0x7F
        fun savePuz(mode: Int, ench: Boolean, elem: Int, shape: Int, raceMask: Int = pRaceMask) {
            if (mode == 0) { ActiveStrategyStore.replaceGroup(WaveShieldCatalog.PUZZLE_EXCLUSIVE_IDS, null); return }
            val packed = (if (mode == 2) 1 else 0) or (if (ench) 2 else 0) or (if (elem in 0..5) ((elem + 1) shl 2) else 0) or ((shape and 0x0F) shl 8)
            ActiveStrategyStore.replaceGroup(
                WaveShieldCatalog.PUZZLE_EXCLUSIVE_IDS,
                WaveShieldChip(
                    "puzzle_shield",
                    s(if (mode == 2) R.string.puzzle_mode_strict else R.string.puzzle_mode_normal),
                    ShieldCategory.SHAPE_AND_PUZZLE,
                    paramInt = packed,
                    paramElementMask = raceMask and 0x7F
                )
            )
        }
        fun isAi(id: String): Boolean = byId[id]?.autoDetected == true
        val puzAi = WaveShieldCatalog.PUZZLE_EXCLUSIVE_IDS.any { isAi(it) }
        val pzRow = hRow(bottomMarginDp = 4)
        pzRow.addView(makeToggle(s(R.string.puzzle_mode_off), pMode == 0, p, weight = 0.8f) { savePuz(0, false, -1, 0, 0) })
        pzRow.addView(makeToggle(s(R.string.puzzle_mode_normal), pMode == 1, p, weight = 1f, aiHighlighted = pMode == 1 && puzAi) { savePuz(1, pEnch, pElem, pShape, pRaceMask) })
        pzRow.addView(makeToggle(s(R.string.puzzle_mode_strict), pMode == 2, p, weight = 1f, marginEndDp = if (pMode > 0) 4 else 0, aiHighlighted = pMode == 2 && puzAi) { savePuz(2, pEnch, pElem, pShape, pRaceMask) })
        if (pMode > 0) {
            pzRow.addView(makeToggle(s(R.string.ov_puzzle_ench), pEnch, p, weight = 0.9f, marginEndDp = 0, aiHighlighted = pEnch && puzAi) { savePuz(pMode, !pEnch, pElem, pShape, pRaceMask) })
        }
        body.addView(pzRow)
        if (pMode > 0) {
            val pzColRow = hRow(bottomMarginDp = 3)
            pzColRow.addView(makeToggle(s(R.string.puzzle_elem_any), pElem < 0, p, weight = 1.45f) { savePuz(pMode, pEnch, -1, pShape, pRaceMask) })
            for (e in 0..5) {
                pzColRow.addView(makeElementBtn(e, pElem == e, p, weight = 1f, marginEndDp = if (e == 5) 0 else 3, aiHighlighted = puzAi) { savePuz(pMode, pEnch, e, pShape, pRaceMask) })
            }
            body.addView(pzColRow)
            body.addView(makeSubLabel(s(R.string.puzzle_race_label), p))
            val pzRaceRow = hRow(bottomMarginDp = 4)
            pzRaceRow.addView(makeToggle(s(R.string.race_any), pRaceMask == 0, p, weight = 1.25f, marginEndDp = 3) { savePuz(pMode, pEnch, pElem, pShape, 0) })
            RaceType.ALL_RACES.forEachIndexed { idx, race ->
                val sel = (pRaceMask and race.bitMask) != 0
                pzRaceRow.addView(
                    makeChip(LocaleHelper.raceShortLabel(lctx, race), padH = 2, weight = 1f, marginEndDp = if (idx == RaceType.ALL_RACES.lastIndex) 0 else 3) {
                        savePuz(pMode, pEnch, pElem, pShape, pRaceMask xor race.bitMask)
                    }.also {
                        if (sel) styleChip(it, ACCENT_PURPLE, Color.WHITE, ACCENT_PURPLE)
                        else styleChip(it, p.chipOffBg, p.chipOffText, p.chipOffStroke)
                    }
                )
            }
            body.addView(pzRaceRow)
        }

        // Sub-group B: Independent Shape Shields — Unified "Shape + Count + Optional Element Color" model
        body.addView(makeSubDivider(p))
        body.addView(makeSubLabel(s(R.string.shape_shield_label), p))
        val forbidCrossOn = "forbid_cross" in activeIds
        val crossChip = byId["cross_shield"] ?: byId["cross_shield_2"] ?: byId["cross_shield_3"]
        val crossAi = WaveShieldCatalog.CROSS_EXCLUSIVE_IDS.any { isAi(it) }
        val cCnt = if (forbidCrossOn) 0 else ((crossChip?.paramInt ?: 0) and 0x0F).let { raw ->
            when {
                crossChip == null -> 0
                raw > 0 -> raw.coerceIn(1, 3)
                crossChip.id == "cross_shield_2" -> 2
                crossChip.id == "cross_shield_3" -> 3
                else -> 1
            }
        }
        val cDist = ((crossChip?.paramInt ?: 0) and 0x20) != 0
        val cColors = (crossChip?.paramElementMask ?: 0) and 0x3F
        fun geoCnt(id: String, maxCnt: Int): Int {
            val c = byId[id] ?: return 0
            return (if (c.paramInt > 0) c.paramInt else 1).coerceIn(1, maxCnt)
        }
        val shapeCounts = listOf(cCnt, geoCnt("l_shape", 3), geoCnt("t_shape", 3), geoCnt("square_2x2", 3), geoCnt("square_3x3", 2))
        val shapeAis = listOf(cCnt > 0 && crossAi, isAi("l_shape"), isAi("t_shape"), isAi("square_2x2"), isAi("square_3x3"))
        val shapeNames = listOf(
            s(R.string.shape_kind_cross),
            s(R.string.shape_kind_l),
            s(R.string.shape_kind_t),
            s(R.string.shape_kind_sq2),
            s(R.string.shape_kind_sq3)
        )
        val shapeFullNames = listOf(
            s(R.string.shape_kind_cross),
            s(R.string.shield_l_shape),
            s(R.string.shield_t_shape),
            s(R.string.shield_sq_2x2),
            s(R.string.shield_sq_3x3)
        )
        val shapeIds = listOf("cross_shield", "l_shape", "t_shape", "square_2x2", "square_3x3")
        val shapeMaxCnts = listOf(3, 3, 3, 3, 2)
        fun saveCross(cnt: Int, dist: Boolean, cols: Int) {
            if (cnt <= 0) { ActiveStrategyStore.replaceGroup(WaveShieldCatalog.CROSS_EXCLUSIVE_IDS, null); return }
            val safeCols = if (Integer.bitCount(cols) > cnt) 0 else cols
            val safeDist = (dist && cnt >= 2) || Integer.bitCount(safeCols) >= 2
            val packed = cnt or (if (safeDist) 0x20 else 0)
            ActiveStrategyStore.replaceGroup(WaveShieldCatalog.CROSS_EXCLUSIVE_IDS, WaveShieldChip("cross_shield", s(R.string.ov_cross_fmt, cnt), ShieldCategory.SHAPE_AND_PUZZLE, paramInt = packed, paramElementMask = safeCols))
        }
        fun saveGeoShape(idx: Int, cnt: Int, cols: Int) {
            val id = shapeIds[idx]
            if (cnt <= 0) { ActiveStrategyStore.removeChip(id); return }
            val safeCnt = cnt.coerceIn(1, shapeMaxCnts[idx])
            val lbl = shapeFullNames[idx] + if (safeCnt >= 2) "×$safeCnt" else ""
            onUpsertWaveChip(WaveShieldChip(id, lbl, ShieldCategory.SHAPE_AND_PUZZLE, paramInt = safeCnt, paramElementMask = cols and 0x3F))
        }
        fun fmtShapeTab(idx: Int): String = if (shapeCounts[idx] > 0) "${shapeNames[idx]}×${shapeCounts[idx]}" else shapeNames[idx]

        // Row 1: Cross | L-Shape | T-Shape
        val shRow1 = hRow(bottomMarginDp = 3)
        for (i in 0..2) {
            shRow1.addView(makeToggle(fmtShapeTab(i), shapeShieldMode == i, p, weight = 1f, marginEndDp = if (i == 2) 0 else 3, aiHighlighted = shapeAis[i]) {
                shapeShieldMode = i; rebuildContent(preserveScroll = true)
            })
        }
        body.addView(shRow1)
        // Row 2: 2x2 | 3x3 | Forbid Cross
        val shRow2 = hRow(bottomMarginDp = 4)
        for (i in 3..4) {
            shRow2.addView(makeToggle(fmtShapeTab(i), shapeShieldMode == i, p, weight = 1f, marginEndDp = 3, aiHighlighted = shapeAis[i]) {
                shapeShieldMode = i; rebuildContent(preserveScroll = true)
            })
        }
        val forbidCrossLbl = s(R.string.shield_forbid_cross)
        shRow2.addView(makeToggle(s(R.string.shape_forbid_cross_short), forbidCrossOn, p, weight = 1f, marginEndDp = 0, aiHighlighted = isAi("forbid_cross")) {
            if (forbidCrossOn) ActiveStrategyStore.removeChip("forbid_cross")
            else ActiveStrategyStore.replaceGroup(
                WaveShieldCatalog.CROSS_EXCLUSIVE_IDS,
                WaveShieldChip("forbid_cross", forbidCrossLbl, ShieldCategory.SHAPE_AND_PUZZLE)
            )
        })
        body.addView(shRow2)

        // Focused Shape Count + Optional Color Box
        val curShCnt = shapeCounts[shapeShieldMode]
        val curShMax = shapeMaxCnts[shapeShieldMode]
        val curShMask = if (shapeShieldMode == 0) cColors else ((byId[shapeIds[shapeShieldMode]]?.paramElementMask ?: 0) and 0x3F)
        val curShAi = shapeAis[shapeShieldMode]
        body.addView(makeSubLabel(s(R.string.shape_count_label_fmt, shapeNames[shapeShieldMode]), p))
        val cntRow = hRow(bottomMarginDp = 4)
        cntRow.addView(makeToggle(s(R.string.cross_off), curShCnt == 0, p, weight = 1f, marginEndDp = 3) {
            if (shapeShieldMode == 0) saveCross(0, false, 0) else saveGeoShape(shapeShieldMode, 0, 0)
        })
        for (cnt in 1..curShMax) {
            cntRow.addView(makeToggle(s(R.string.shape_count_fmt, cnt), curShCnt == cnt, p, weight = 1f, marginEndDp = if (cnt == curShMax) 0 else 3, aiHighlighted = curShCnt == cnt && curShAi) {
                if (shapeShieldMode == 0) {
                    val nxtCols = if (cnt != cCnt && Integer.bitCount(cColors) > cnt) 0 else cColors
                    saveCross(cnt, cDist && cnt >= 2, nxtCols)
                } else {
                    saveGeoShape(shapeShieldMode, cnt, curShMask)
                }
            })
        }
        body.addView(cntRow)
        if (curShCnt > 0) {
            if (shapeShieldMode == 0 && curShCnt >= 2) {
                val cdRow = hRow(bottomMarginDp = 3)
                cdRow.addView(makeToggle(s(R.string.cross_distinct_switch), cDist, p, weight = 1f, marginEndDp = 0, aiHighlighted = cDist && crossAi) {
                    saveCross(cCnt, !cDist, if (cDist && Integer.bitCount(cColors) >= 2) 0 else cColors)
                })
                body.addView(cdRow)
            }
            val colorCap = if (shapeShieldMode == 0) s(R.string.cross_colors_label, curShCnt) else s(R.string.shape_elem_opt_fmt, shapeNames[shapeShieldMode])
            body.addView(makeSubLabel(colorCap, p))
            val colRow = hRow(bottomMarginDp = 4)
            colRow.addView(makeToggle(s(R.string.puzzle_elem_any), curShMask == 0, p, weight = 1.35f, marginEndDp = 3) {
                if (shapeShieldMode == 0) saveCross(cCnt, cDist, 0) else saveGeoShape(shapeShieldMode, curShCnt, 0)
            })
            for (e in 0..5) {
                val bit = 1 shl e
                colRow.addView(makeElementBtn(e, (curShMask and bit) != 0, p, weight = 1f, marginEndDp = if (e == 5) 0 else 3, aiHighlighted = curShAi) {
                    if (shapeShieldMode == 0) {
                        val isOn = (cColors and bit) != 0
                        val nxt = if (isOn) cColors and bit.inv()
                        else if (Integer.bitCount(cColors) < cCnt) cColors or bit
                        else { val lb = cColors and -cColors; (cColors and lb.inv()) or bit }
                        saveCross(cCnt, cDist || Integer.bitCount(nxt) >= 2, nxt)
                    } else {
                        saveGeoShape(shapeShieldMode, curShCnt, curShMask xor bit)
                    }
                })
            }
            body.addView(colRow)
        }

        // Sub-group C: Column Amelioration 1..6 (with 全直排 ≥ 4 消) & Row Elimination 1..5
        body.addView(makeSubDivider(p))
        body.addView(makeSubLabel(s(R.string.section_columns), p))
        val allColRow = hRow(bottomMarginDp = 4)
        val allColsLbl = s(R.string.shield_all_cols)
        allColRow.addView(makeToggle(allColsLbl, "all_columns_ameliorate" in activeIds, p, weight = 1f, marginEndDp = 0, aiHighlighted = isAi("all_columns_ameliorate")) {
            onToggleWaveChip(WaveShieldChip("all_columns_ameliorate", allColsLbl, ShieldCategory.SHAPE_AND_PUZZLE))
        })
        body.addView(allColRow)
        for (rowIdx in 0..1) {
            val cRow = hRow(bottomMarginDp = 4)
            for (offset in 0..2) {
                val c = rowIdx * 3 + offset
                val rule = cfg.columnRules.getOrElse(c) { ColumnAmeliorationRule() }
                val lbl = if (!rule.enabled) s(R.string.col_off_fmt, c + 1) else s(R.string.col_on_fmt, c + 1, rule.minOrbs)
                cRow.addView(makeToggle(lbl, rule.enabled, p, weight = 1f, marginEndDp = if (offset == 2) 0 else 4) {
                    onUpdateActivePresetConfig { cur ->
                        val nxt = when {
                            !rule.enabled -> rule.copy(enabled = true, minOrbs = 3)
                            rule.minOrbs == 3 -> rule.copy(enabled = true, minOrbs = 4)
                            rule.minOrbs == 4 -> rule.copy(enabled = true, minOrbs = 5)
                            else -> rule.copy(enabled = false, minOrbs = 4)
                        }
                        cur.copy(columnRules = cur.columnRules.toMutableList().also { it[c] = nxt })
                    }
                })
            }
            body.addView(cRow)
        }

        body.addView(makeSubLabel(s(R.string.section_rows_amel), p))
        val rwRow1 = hRow(bottomMarginDp = 4)
        for (r in 0..2) {
            val rule = cfg.rowRules.getOrElse(r) { RowBonusRule() }
            val lbl = if (!rule.enabled) s(R.string.row_off_fmt, r + 1) else s(R.string.row_on_fmt, r + 1, 6)
            rwRow1.addView(makeToggle(lbl, rule.enabled, p, weight = 1f, marginEndDp = if (r == 2) 0 else 4) {
                onUpdateActivePresetConfig { cur ->
                    cur.copy(rowRules = cur.rowRules.toMutableList().also { it[r] = rule.copy(enabled = !rule.enabled) })
                }
            })
        }
        body.addView(rwRow1)
        val rwRow2 = hRow(bottomMarginDp = 0)
        for (r in 3..4) {
            val rule = cfg.rowRules.getOrElse(r) { RowBonusRule() }
            val lbl = if (!rule.enabled) s(R.string.row_off_fmt, r + 1) else s(R.string.row_on_fmt, r + 1, 6)
            rwRow2.addView(makeToggle(lbl, rule.enabled, p, weight = 1f, marginEndDp = if (r == 4) 0 else 4) {
                onUpdateActivePresetConfig { cur ->
                    cur.copy(rowRules = cur.rowRules.toMutableList().also { it[r] = rule.copy(enabled = !rule.enabled) })
                }
            })
        }
        body.addView(rwRow2)
    }

    private fun buildPathAndSafetyCardBody(
        body: LinearLayout,
        cfg: RuleConfig,
        byId: Map<String, WaveShieldChip>,
        activeIds: Set<String>,
        p: OverlayPalette
    ) {
        fun isAi(id: String): Boolean = byId[id]?.autoDetected == true
        val burnChip = byId["zero_trail_burning"]
        val burnOn = burnChip != null
        val burnLen = (burnChip?.paramInt ?: 0) and 0xFF
        val burnHurts = ((burnChip?.paramInt ?: 0) ushr 8) and 0xFF
        val ptRow1 = hRow(bottomMarginDp = 4)
        ptRow1.addView(makeToggle(s(R.string.ov_burn_path), burnOn, p, weight = 1.1f, marginEndDp = if (burnOn) 4 else 0, aiHighlighted = isAi("zero_trail_burning")) {
            if (burnOn) ActiveStrategyStore.removeChip("zero_trail_burning")
            else onUpsertWaveChip(WaveShieldChip("zero_trail_burning", s(R.string.burn_path_title), ShieldCategory.HAZARD_AND_PATH, paramInt = 0))
        })
        if (burnOn) {
            ptRow1.addView(makeChip(s(if (burnLen == 6) R.string.ov_burn_len_6 else R.string.ov_burn_len_max), weight = 0.9f) {
                val nLen = if (burnLen == 6) 0 else 6
                onUpsertWaveChip(WaveShieldChip("zero_trail_burning", s(R.string.burn_path_title), ShieldCategory.HAZARD_AND_PATH, paramInt = nLen or (burnHurts shl 8)))
            }.also { styleChip(it, p.secondaryContainer, p.onSecondaryContainer, null) })
            ptRow1.addView(makeChip(s(R.string.ov_burn_hurts_fmt, burnHurts), weight = 0.8f, marginEndDp = 0) {
                val nH = (burnHurts + 1) % 6
                onUpsertWaveChip(WaveShieldChip("zero_trail_burning", s(R.string.burn_path_title), ShieldCategory.HAZARD_AND_PATH, paramInt = burnLen or (nH shl 8)))
            }.also { styleChip(it, p.secondaryContainer, p.onSecondaryContainer, null) })
        }
        body.addView(ptRow1)

        body.addView(makeSubLabel(s(R.string.burn_tile_hurts_label), p))
        body.addView(makeStepperRow("${cfg.maxBurningTileHurts} ${s(R.string.unit_times)}", p, {
            onUpdateActivePresetConfig { it.copy(maxBurningTileHurts = (it.maxBurningTileHurts - 1).coerceIn(0, 10)) }
        }, {
            onUpdateActivePresetConfig { it.copy(maxBurningTileHurts = (it.maxBurningTileHurts + 1).coerceIn(0, 10)) }
        }))
        body.addView(makeSubLabel(s(R.string.miasma_hurts_label), p))
        body.addView(makeStepperRow("${cfg.maxMiasmaHits} ${s(R.string.unit_times)}", p, {
            onUpdateActivePresetConfig { it.copy(maxMiasmaHits = (it.maxMiasmaHits - 1).coerceIn(0, 5)) }
        }, {
            onUpdateActivePresetConfig { it.copy(maxMiasmaHits = (it.maxMiasmaHits + 1).coerceIn(0, 5)) }
        }))

        body.addView(makeSubDivider(p))
        val ptRowTl = hRow(bottomMarginDp = 4)
        ptRowTl.addView(makeToggle(s(R.string.shield_traffic_light), "traffic_light" in activeIds, p, weight = 1f, aiHighlighted = isAi("traffic_light")) {
            onToggleWaveChip(WaveShieldChip("traffic_light", s(R.string.shield_traffic_light), ShieldCategory.HAZARD_AND_PATH))
        })
        ptRowTl.addView(makeToggle(s(R.string.shield_trail_corrosion), "trail_corrosion" in activeIds, p, weight = 1f, marginEndDp = 0, aiHighlighted = isAi("trail_corrosion")) {
            onToggleWaveChip(WaveShieldChip("trail_corrosion", s(R.string.shield_trail_corrosion), ShieldCategory.HAZARD_AND_PATH, paramInt = 15))
        })
        body.addView(ptRowTl)
        val ptRow2 = hRow(bottomMarginDp = 4)
        ptRow2.addView(makeToggle(s(R.string.shield_step_hurt), "step_hurt_minimize" in activeIds, p, weight = 1f, aiHighlighted = isAi("step_hurt_minimize")) {
            onToggleWaveChip(WaveShieldChip("step_hurt_minimize", s(R.string.shield_step_hurt), ShieldCategory.HAZARD_AND_PATH))
        })
        ptRow2.addView(makeToggle(s(R.string.shield_char_terrain), "char_orb_terrain" in activeIds, p, weight = 1f, aiHighlighted = isAi("char_orb_terrain")) {
            onToggleWaveChip(WaveShieldChip("char_orb_terrain", s(R.string.shield_char_terrain), ShieldCategory.HAZARD_AND_PATH))
        })
        ptRow2.addView(makeToggle(s(R.string.shield_weijian_burst), "weijian_burst" in activeIds, p, weight = 1f, marginEndDp = 0, aiHighlighted = isAi("weijian_burst")) {
            onToggleWaveChip(WaveShieldChip("weijian_burst", s(R.string.shield_weijian_burst), ShieldCategory.HAZARD_AND_PATH))
        })
        body.addView(ptRow2)

        body.addView(makeSubDivider(p))
        body.addView(makeSubLabel(s(R.string.hazard_policy_section), p))
        val hzRow1 = hRow(bottomMarginDp = 4)
        hzRow1.addView(makeToggle(s(R.string.switch_must_clear_elec), cfg.mustClearElectrified, p, weight = 1f) {
            onUpdateActivePresetConfig { it.copy(mustClearElectrified = !it.mustClearElectrified) }
        })
        hzRow1.addView(makeToggle(s(R.string.switch_must_clear_blood), cfg.mustClearBloodDrain, p, weight = 1f, marginEndDp = 0) {
            onUpdateActivePresetConfig { it.copy(mustClearBloodDrain = !it.mustClearBloodDrain) }
        })
        body.addView(hzRow1)
        val hzRow2 = hRow(bottomMarginDp = 4)
        hzRow2.addView(makeToggle(s(R.string.switch_must_clear_burning), cfg.mustClearBurning, p, weight = 1f) {
            onUpdateActivePresetConfig { it.copy(mustClearBurning = !it.mustClearBurning) }
        })
        hzRow2.addView(makeToggle(s(R.string.switch_must_clear_bomb), cfg.mustClearBomb, p, weight = 1f, marginEndDp = 0) {
            onUpdateActivePresetConfig { it.copy(mustClearBomb = !it.mustClearBomb) }
        })
        body.addView(hzRow2)
        val hzRow3 = hRow(bottomMarginDp = 4)
        hzRow3.addView(makeToggle(s(R.string.switch_must_clear_foam), cfg.mustClearFoam, p, weight = 1f) {
            onUpdateActivePresetConfig { it.copy(mustClearFoam = !it.mustClearFoam) }
        })
        hzRow3.addView(makeToggle(s(R.string.switch_prio_frozen), cfg.prioritizeFrozen, p, weight = 1f, marginEndDp = 0) {
            onUpdateActivePresetConfig { it.copy(prioritizeFrozen = !it.prioritizeFrozen) }
        })
        body.addView(hzRow3)
        val hzRow4 = hRow(bottomMarginDp = 0)
        hzRow4.addView(makeToggle(s(R.string.switch_prio_petrified), cfg.prioritizePetrifiedClear, p, weight = 1f) {
            onUpdateActivePresetConfig { it.copy(prioritizePetrifiedClear = !it.prioritizePetrifiedClear) }
        })
        hzRow4.addView(makeToggle(s(R.string.switch_hit_weathered), cfg.allowHitWeatheredToClear, p, weight = 1f, marginEndDp = 0) {
            onUpdateActivePresetConfig { it.copy(allowHitWeatheredToClear = !it.allowHitWeatheredToClear) }
        })
        body.addView(hzRow4)
    }

    private fun buildBudgetAndStartCardBody(
        body: LinearLayout,
        cfg: RuleConfig,
        byId: Map<String, WaveShieldChip>,
        activeIds: Set<String>,
        p: OverlayPalette
    ) {
        fun isAi(id: String): Boolean = byId[id]?.autoDetected == true
        val effSteps = if (cfg.useSystemSteps) settings.maxSteps else cfg.maxSteps
        val stepsHdrRow = hRow(bottomMarginDp = 3)
        stepsHdrRow.addView(TextView(context).apply {
            text = "${s(R.string.unit_steps)}: $effSteps"
            textSize = 10f; typeface = Typeface.DEFAULT_BOLD; setTextColor(p.primary)
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
        })
        stepsHdrRow.addView(makeToggle(s(if (cfg.useSystemSteps) R.string.budget_follow_system else R.string.budget_override_strategy), cfg.useSystemSteps, p, marginEndDp = 0) {
            onUpdateActivePresetConfig { it.copy(useSystemSteps = !it.useSystemSteps) }
        })
        body.addView(stepsHdrRow)

        val stepsRow = hRow(bottomMarginDp = 4)
        listOf(30, 60, 100, 150, 200).forEachIndexed { idx, st ->
            stepsRow.addView(makeToggle("$st", !cfg.useSystemSteps && cfg.maxSteps == st, p, weight = 1f, marginEndDp = if (idx == 4) 0 else 4) {
                onUpdateActivePresetConfig { it.copy(maxSteps = st, useSystemSteps = false) }
            })
        }
        body.addView(stepsRow)

        // 4-Mode Wave Hard Step Controller (≤N步 | A~B步 | 恰好=N步)
        val limStepRow = hRow(bottomMarginDp = 4)
        limStepRow.addView(makeToggle(s(R.string.shield_step_limit_fmt, stepLimitVal), "step_limit" in activeIds, p, weight = 1f, aiHighlighted = isAi("step_limit")) {
            if ("step_limit" in activeIds) ActiveStrategyStore.removeChip("step_limit")
            else ActiveStrategyStore.replaceGroup(
                WaveShieldCatalog.STEP_EXCLUSIVE_IDS,
                WaveShieldChip("step_limit", s(R.string.shield_step_limit_fmt, stepLimitVal), ShieldCategory.HAZARD_AND_PATH, paramInt = stepLimitVal)
            )
        })
        limStepRow.addView(makeToggle(s(R.string.shield_step_range_fmt, stepRangeMinVal, stepRangeMaxVal), "step_range" in activeIds, p, weight = 1.1f, aiHighlighted = isAi("step_range")) {
            if ("step_range" in activeIds) ActiveStrategyStore.removeChip("step_range")
            else ActiveStrategyStore.replaceGroup(
                WaveShieldCatalog.STEP_EXCLUSIVE_IDS,
                WaveShieldChip("step_range", s(R.string.shield_step_range_fmt, stepRangeMinVal, stepRangeMaxVal), ShieldCategory.HAZARD_AND_PATH, paramInt = stepRangeMinVal or (stepRangeMaxVal shl 8))
            )
        })
        limStepRow.addView(makeToggle(s(R.string.shield_exact_steps_fmt, exactStepsVal), "exact_steps" in activeIds, p, weight = 1f, marginEndDp = 0, aiHighlighted = isAi("exact_steps")) {
            if ("exact_steps" in activeIds) ActiveStrategyStore.removeChip("exact_steps")
            else ActiveStrategyStore.replaceGroup(
                WaveShieldCatalog.STEP_EXCLUSIVE_IDS,
                WaveShieldChip("exact_steps", s(R.string.shield_exact_steps_fmt, exactStepsVal), ShieldCategory.HAZARD_AND_PATH, paramInt = exactStepsVal)
            )
        })
        body.addView(limStepRow)
        if ("step_limit" in activeIds) {
            body.addView(makeStepperRow("≤ $stepLimitVal ${s(R.string.unit_steps)}", p, {
                stepLimitVal = (stepLimitVal - 1).coerceIn(2, 60)
                onUpsertWaveChip(WaveShieldChip("step_limit", s(R.string.shield_step_limit_fmt, stepLimitVal), ShieldCategory.HAZARD_AND_PATH, paramInt = stepLimitVal))
            }, {
                stepLimitVal = (stepLimitVal + 1).coerceIn(2, 60)
                onUpsertWaveChip(WaveShieldChip("step_limit", s(R.string.shield_step_limit_fmt, stepLimitVal), ShieldCategory.HAZARD_AND_PATH, paramInt = stepLimitVal))
            }))
        }
        if ("exact_steps" in activeIds) {
            body.addView(makeStepperRow("= $exactStepsVal ${s(R.string.unit_steps)}", p, {
                exactStepsVal = (exactStepsVal - 1).coerceIn(1, 100)
                onUpsertWaveChip(WaveShieldChip("exact_steps", s(R.string.shield_exact_steps_fmt, exactStepsVal), ShieldCategory.HAZARD_AND_PATH, paramInt = exactStepsVal))
            }, {
                exactStepsVal = (exactStepsVal + 1).coerceIn(1, 100)
                onUpsertWaveChip(WaveShieldChip("exact_steps", s(R.string.shield_exact_steps_fmt, exactStepsVal), ShieldCategory.HAZARD_AND_PATH, paramInt = exactStepsVal))
            }))
        }
        if ("step_range" in activeIds) {
            fun saveRange(lo: Int, hi: Int) {
                stepRangeMinVal = lo.coerceIn(1, 180)
                stepRangeMaxVal = hi.coerceIn(stepRangeMinVal, 200)
                onUpsertWaveChip(
                    WaveShieldChip("step_range", s(R.string.shield_step_range_fmt, stepRangeMinVal, stepRangeMaxVal), ShieldCategory.HAZARD_AND_PATH, paramInt = stepRangeMinVal or (stepRangeMaxVal shl 8))
                )
            }
            val rRow = hRow(bottomMarginDp = 4)
            rRow.addView(makeChip("−", padH = 6) { saveRange(stepRangeMinVal - 1, stepRangeMaxVal) }.also { styleChip(it, p.chipOffBg, p.onSurface, p.chipOffStroke) })
            rRow.addView(makeChip("${s(R.string.step_range_min_label)}:$stepRangeMinVal", weight = 1f) {}.also { styleChip(it, p.secondaryContainer, p.onSecondaryContainer, null) })
            rRow.addView(makeChip("+", padH = 6) { saveRange(stepRangeMinVal + 1, maxOf(stepRangeMaxVal, stepRangeMinVal + 1)) }.also { styleChip(it, p.chipOffBg, p.onSurface, p.chipOffStroke) })
            rRow.addView(makeChip("−", padH = 6) { saveRange(minOf(stepRangeMinVal, stepRangeMaxVal - 1), stepRangeMaxVal - 1) }.also { styleChip(it, p.chipOffBg, p.onSurface, p.chipOffStroke) })
            rRow.addView(makeChip("${s(R.string.step_range_max_label)}:$stepRangeMaxVal", weight = 1f) {}.also { styleChip(it, p.secondaryContainer, p.onSecondaryContainer, null) })
            rRow.addView(makeChip("+", padH = 6, marginEndDp = 0) { saveRange(stepRangeMinVal, stepRangeMaxVal + 1) }.also { styleChip(it, p.chipOffBg, p.onSurface, p.chipOffStroke) })
            body.addView(rRow)
        }

        // Unified Compute SeekBar + Strategy Diagonal Override (TOS isolated)
        body.addView(makeSubDivider(p))
        val effBeam = if (cfg.useSystemBeam) settings.beamWidthFor(GameProfile.TOS) else cfg.beamWidth
        val beamHdrRow = hRow(bottomMarginDp = 2)
        val beamLabel = TextView(context).apply {
            text = "${s(R.string.slider_beam)}: $effBeam"
            textSize = 10f; typeface = Typeface.DEFAULT_BOLD; setTextColor(p.primary)
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
        }
        beamHdrRow.addView(beamLabel)
        beamHdrRow.addView(makeToggle(s(if (cfg.useSystemBeam) R.string.budget_follow_system else R.string.budget_override_strategy), cfg.useSystemBeam, p, marginEndDp = 0) {
            onUpdateActivePresetConfig { it.copy(useSystemBeam = !it.useSystemBeam) }
        })
        body.addView(beamHdrRow)
        body.addView(makeComputeSeekBar(effBeam, p, beamLabel) { newBeam ->
            onUpdateActivePresetConfig { it.copy(beamWidth = newBeam, useSystemBeam = false) }
        })

        body.addView(makeSubLabel(s(R.string.diag_move_strategy_label), p))
        val diagRow = hRow(bottomMarginDp = 4)
        diagRow.addView(makeToggle(s(R.string.diag_follow_system), cfg.useSystemDiagonal, p, weight = 1f) {
            onUpdateActivePresetConfig { it.copy(useSystemDiagonal = true) }
        })
        diagRow.addView(makeToggle(s(R.string.diag_force_on), !cfg.useSystemDiagonal && cfg.allowDiagonalMove, p, weight = 1f) {
            onUpdateActivePresetConfig { it.copy(useSystemDiagonal = false, allowDiagonalMove = true) }
        })
        diagRow.addView(makeToggle(s(R.string.diag_force_off), !cfg.useSystemDiagonal && !cfg.allowDiagonalMove, p, weight = 1f, marginEndDp = 0) {
            onUpdateActivePresetConfig { it.copy(useSystemDiagonal = false, allowDiagonalMove = false) }
        })
        body.addView(diagRow)

        // Start Position & Character Orb
        body.addView(makeSubDivider(p))
        body.addView(makeSubLabel(s(R.string.section_start_char), p))
        val stRow = hRow(bottomMarginDp = 4)
        listOf(StartPointPreset.ANY to s(R.string.start_any), StartPointPreset.BOTTOM_LEFT to s(R.string.start_bl), StartPointPreset.BOTTOM_RIGHT to s(R.string.start_br))
            .forEachIndexed { idx, (sp, lbl) ->
                stRow.addView(makeToggle(lbl, cfg.startPreset == sp && "traffic_light" !in activeIds, p, weight = 1f, marginEndDp = if (idx == 2) 0 else 4) {
                    ActiveStrategyStore.removeChip("traffic_light")
                    onUpdateActivePresetConfig { it.copy(startPreset = sp) }
                })
            }
        body.addView(stRow)
        val tlRow = hRow(bottomMarginDp = 4)
        tlRow.addView(makeToggle(s(R.string.shield_traffic_light), "traffic_light" in activeIds, p, weight = 1f, aiHighlighted = isAi("traffic_light")) {
            onToggleWaveChip(WaveShieldChip("traffic_light", s(R.string.shield_traffic_light), ShieldCategory.HAZARD_AND_PATH))
        })
        tlRow.addView(makeToggle(s(R.string.char_auto_buoy), cfg.autoDetectStartingBuoy, p, weight = 1f, marginEndDp = 0) {
            onUpdateActivePresetConfig { it.copy(autoDetectStartingBuoy = !it.autoDetectStartingBuoy) }
        })
        body.addView(tlRow)
        val startElemMask = (byId["start_element_shield"]?.paramElementMask ?: 0) and 0x3F
        body.addView(makeSubLabel(s(R.string.start_element_label), p))
        val seStartRow = hRow(bottomMarginDp = 4)
        seStartRow.addView(makeToggle(s(R.string.puzzle_elem_any), startElemMask == 0, p, weight = 1.35f, marginEndDp = 3) {
            ActiveStrategyStore.removeChip("start_element_shield")
        })
        for (e in 0..5) {
            val bit = 1 shl e
            seStartRow.addView(makeElementBtn(e, (startElemMask and bit) != 0, p, weight = 1f, marginEndDp = if (e == 5) 0 else 3, aiHighlighted = isAi("start_element_shield")) {
                val next = startElemMask xor bit
                if (next == 0) ActiveStrategyStore.removeChip("start_element_shield")
                else {
                    val names = (0..5).filter { (next and (1 shl it)) != 0 }.joinToString("") { LocaleHelper.elementLabel(lctx, it) }
                    onUpsertWaveChip(WaveShieldChip("start_element_shield", s(R.string.start_element_fmt, names), ShieldCategory.HAZARD_AND_PATH, paramElementMask = next))
                }
            })
        }
        body.addView(seStartRow)
        val chRow = hRow(bottomMarginDp = if (cfg.useCharacterOrb) 4 else 0)
        chRow.addView(makeToggle(s(R.string.char_off), !cfg.useCharacterOrb, p, weight = 1f) {
            onUpdateActivePresetConfig { it.copy(useCharacterOrb = false) }
        })
        for (c in 0..5) {
            chRow.addView(makeToggle("${c + 1}", cfg.useCharacterOrb && cfg.characterOrbCol == c, p, weight = 0.8f, marginEndDp = if (c == 5) 0 else 3) {
                onUpdateActivePresetConfig { it.copy(useCharacterOrb = true, characterOrbCol = c) }
            })
        }
        body.addView(chRow)
        if (cfg.useCharacterOrb) {
            val chElRow = hRow(bottomMarginDp = 0)
            chElRow.addView(makeToggle(s(R.string.char_elem_auto), cfg.characterOrbAutoElement, p, weight = 1.25f) {
                onUpdateActivePresetConfig { it.copy(characterOrbAutoElement = true) }
            })
            val elems = listOf(Element.WATER, Element.FIRE, Element.WOOD, Element.LIGHT, Element.DARK)
            elems.forEachIndexed { idx, el ->
                val lbl = LocaleHelper.elementLabel(lctx, el.code)
                chElRow.addView(makeToggle(lbl, !cfg.characterOrbAutoElement && cfg.characterOrbElement == el, p, weight = 0.85f, marginEndDp = if (idx == elems.lastIndex) 0 else 3) {
                    onUpdateActivePresetConfig { it.copy(characterOrbAutoElement = false, characterOrbElement = el) }
                })
            }
            body.addView(chElRow)
        }
    }

    private fun buildLeaderAndTraitsCardBody(
        body: LinearLayout,
        cfg: RuleConfig,
        isHeartAll: Boolean,
        isLightDark: Boolean,
        isWfg: Boolean,
        p: OverlayPalette
    ) {
        body.addView(makeSubLabel(s(R.string.section_link_preset), p))
        val lnkRow = hRow(bottomMarginDp = 4)
        lnkRow.addView(makeToggle(s(R.string.link_standard), !isHeartAll && !isLightDark && !isWfg, p, weight = 1f) {
            onUpdateActivePresetConfig { it.copy(compatibleLinkMask = List(6) { idx -> 1 shl idx }) }
        })
        lnkRow.addView(makeToggle(s(R.string.link_heart_all), isHeartAll, p, weight = 1f) {
            onUpdateActivePresetConfig { it.copy(compatibleLinkMask = List(6) { e -> if (e == 5) 0x3F else ((1 shl e) or (1 shl 5)) }) }
        })
        lnkRow.addView(makeToggle(s(R.string.link_light_dark), isLightDark, p, weight = 1f) {
            val ld = (1 shl 3) or (1 shl 4)
            onUpdateActivePresetConfig { it.copy(compatibleLinkMask = List(6) { e -> if (e == 3 || e == 4) ld else (1 shl e) }) }
        })
        lnkRow.addView(makeToggle(s(R.string.link_wfg), isWfg, p, weight = 1f, marginEndDp = 0) {
            onUpdateActivePresetConfig { it.copy(compatibleLinkMask = List(6) { e -> if (e in 0..2) 0x07 else (1 shl e) }) }
        })
        body.addView(lnkRow)

        body.addView(makeSubDivider(p))
        body.addView(makeSubLabel(s(R.string.section_strategy_switches), p))
        val swRow1 = hRow(bottomMarginDp = 4)
        swRow1.addView(makeToggle(s(R.string.tag_split_three), cfg.forceSplitThree, p, weight = 1f) {
            onUpdateActivePresetConfig { it.copy(forceSplitThree = !it.forceSplitThree) }
        })
        swRow1.addView(makeToggle(s(R.string.tag_first_only), cfg.firstWaveOnlyScoring, p, weight = 1f) {
            onUpdateActivePresetConfig { it.copy(firstWaveOnlyScoring = !it.firstWaveOnlyScoring) }
        })
        swRow1.addView(makeToggle(s(R.string.tag_diag_match), cfg.allowDiagonalMatch, p, weight = 1f, marginEndDp = 0) {
            onUpdateActivePresetConfig { it.copy(allowDiagonalMatch = !it.allowDiagonalMatch) }
        })
        body.addView(swRow1)
        val swRow2 = hRow(bottomMarginDp = 0)
        swRow2.addView(makeToggle(s(R.string.switch_prefer_ench), cfg.preferEnchanted, p, weight = 1f) {
            onUpdateActivePresetConfig { it.copy(preferEnchanted = !it.preferEnchanted) }
        })
        swRow2.addView(makeToggle(s(R.string.switch_prefer_race), cfg.preferRace, p, weight = 1f, marginEndDp = 0) {
            onUpdateActivePresetConfig { it.copy(preferRace = !it.preferRace) }
        })
        body.addView(swRow2)
    }

    // ==================== TAB 2: 系统设置 (6 Single-Open Colored Accordions — Strictly Isolated per Game!) ====================
    private fun buildSettingsTab(p: OverlayPalette) {
        addInfoBanner(s(R.string.priority_tier_hint_settings), p)

        val activeProfile = settings.activeGameProfile
        val isPad0 = activeProfile == GameProfile.PAD0
        val isPadFamily = activeProfile.isPadFamily
        val activeSteps = settings.maxStepsFor(activeProfile)
        val activeBeam = settings.beamWidthFor(activeProfile)
        val activeStepMs = settings.stepDurationMsFor(activeProfile)
        val activeUseAi = settings.useAiRecognizerFor(activeProfile)
        val activeShowBadges = settings.showOrbBadgesOnPathFor(activeProfile)
        val activeTestMode = settings.testModeOnlyDrawFor(activeProfile)
        val activeDiag = settings.allowDiagonalFor(activeProfile)
        val activeShowStop = settings.showEmergencyStopFor(activeProfile)
        val activeShowRec = settings.showFloatingRecordButtonFor(activeProfile)
        val activeCaptureMode = settings.captureModeFor(activeProfile)
        val activeTouchMode = settings.touchEngineModeFor(activeProfile)
        val activeCollector = settings.trainingDataCollectionFor(activeProfile)
        val activeBarVertical = settings.floatingBarVerticalFor(activeProfile)
        val activeBarDockRight = settings.floatingBarDockRightFor(activeProfile)

        // Card 0 (Blue): Solver Engine & System Steps (strictly per-game!)
        val s0Summary = "${activeSteps}${s(R.string.unit_steps)} · ${s(R.string.tag_beam_fmt, activeBeam)}"
        addAccordionGroupCard(0, s(R.string.section_engine_steps), s0Summary, true, ACCENT_BLUE, p, R.string.help_engine_settings_title, R.string.help_engine_settings_body)?.let { engBody ->
            engBody.addView(makeSubLabel(s(R.string.ov_steps_hdr_fmt, activeSteps), p))
            val stepPresets = when (activeProfile) {
                GameProfile.PAD0 -> listOf(28, 40, 52, 64, 80)
                GameProfile.PAD_CLASSIC -> listOf(30, 45, 60, 80, 120)
                GameProfile.TOS -> listOf(30, 60, 100, 150, 200)
            }
            val stepRow = hRow(bottomMarginDp = 5)
            stepPresets.forEachIndexed { idx, st ->
                stepRow.addView(makeToggle("$st", activeSteps == st, p, weight = 1f, marginEndDp = if (idx == 4) 0 else 4) {
                    onUpdateSettings { it.withMaxStepsFor(it.activeGameProfile, st) }
                })
            }
            engBody.addView(stepRow)

            val beamLbl = TextView(context).apply {
                text = "${s(R.string.slider_beam)}: $activeBeam"
                textSize = 10f; typeface = Typeface.DEFAULT_BOLD; setTextColor(p.primary)
            }
            engBody.addView(beamLbl)
            engBody.addView(makeComputeSeekBar(activeBeam, p, beamLbl) { nb ->
                onUpdateSettings { it.withBeamWidthFor(it.activeGameProfile, nb) }
            })

            if (!isPadFamily) {
                engBody.addView(makeSubDivider(p))
                val solveSecLabel = String.format(java.util.Locale.US, "%.2fs", settings.holdReplanSolveTimeMs / 1000.0)
                engBody.addView(makeSubLabel(s(R.string.ov_hold_solve_hdr_fmt, solveSecLabel), p))
                val holdSolveRow = hRow(bottomMarginDp = 0)
                val holdPresets = listOf("0.3s" to 300L, "0.6s" to 600L, "1.2s" to 1200L, "2.0s" to 2000L, "3.5s" to 3500L)
                holdPresets.forEachIndexed { idx, (lbl, ms) ->
                    holdSolveRow.addView(
                        makeToggle(
                            lbl,
                            settings.holdReplanSolveTimeMs == ms,
                            p,
                            weight = 1f,
                            marginEndDp = if (idx == holdPresets.lastIndex) 0 else 4
                        ) {
                            onUpdateSettings { it.copy(holdReplanSolveTimeMs = ms) }
                        }
                    )
                }
                engBody.addView(holdSolveRow)
            }
        }

        // Card 1 (Indigo): AI Vision (TOS: 6 switches; P&D 0 / Classic P&D: 2 isolated board-vision switches!)
        val aiTotalCnt = if (isPadFamily) 2 else 6
        val aiOnCnt = if (isPadFamily) {
            listOf(activeUseAi, activeShowBadges).count { it }
        } else {
            listOf(
                activeUseAi,
                settings.autoCapturePreBattleStageInfo,
                settings.autoCaptureInBattleEnemyInfo,
                settings.autoEnemyIconDetectEnabled,
                settings.calibration.autoDetectWeijian,
                activeShowBadges
            ).count { it }
        }
        val aiTitle = s(if (isPadFamily) R.string.section_ai_vision_pad else R.string.section_ai_vision)
        addAccordionGroupCard(1, aiTitle, "$aiOnCnt/$aiTotalCnt", aiOnCnt > 0, ACCENT_INDIGO, p, R.string.help_ai_vision_title, R.string.help_ai_vision_body)?.let { aiBody ->
            if (aiEngineStatusLabel.isNotBlank()) {
                aiBody.addView(makeSubLabel(s(R.string.ai_engine_active_fmt, aiEngineStatusLabel), p))
            }
            if (isPadFamily) {
                val aiRow = hRow(bottomMarginDp = 0)
                aiRow.addView(makeToggle(s(R.string.ov_ai_board_short), activeUseAi, p, weight = 1f) {
                    onUpdateSettings { it.withUseAiRecognizerFor(it.activeGameProfile, !it.useAiRecognizerFor(it.activeGameProfile)) }
                })
                aiRow.addView(makeToggle(s(R.string.ov_orb_badges), activeShowBadges, p, weight = 1f, marginEndDp = 0) {
                    onUpdateSettings { it.withShowOrbBadgesOnPathFor(it.activeGameProfile, !it.showOrbBadgesOnPathFor(it.activeGameProfile)) }
                })
                aiBody.addView(aiRow)
            } else {
                val aiRow1 = hRow(bottomMarginDp = 4)
                aiRow1.addView(makeToggle(s(R.string.ov_ai_board_short), activeUseAi, p, weight = 1f) {
                    onUpdateSettings { it.withUseAiRecognizerFor(it.activeGameProfile, !it.useAiRecognizerFor(it.activeGameProfile)) }
                })
                aiRow1.addView(makeToggle(s(R.string.ov_ai_pre_battle_short), settings.autoCapturePreBattleStageInfo, p, weight = 1f) {
                    onUpdateSettings { it.copy(autoCapturePreBattleStageInfo = !it.autoCapturePreBattleStageInfo) }
                })
                aiRow1.addView(makeToggle(s(R.string.ov_ai_in_battle_short), settings.autoCaptureInBattleEnemyInfo, p, weight = 1f, marginEndDp = 0) {
                    onUpdateSettings { it.copy(autoCaptureInBattleEnemyInfo = !it.autoCaptureInBattleEnemyInfo) }
                })
                aiBody.addView(aiRow1)

                val aiRow2 = hRow(bottomMarginDp = 0)
                aiRow2.addView(makeToggle(s(R.string.ov_ai_icon_short), settings.autoEnemyIconDetectEnabled, p, weight = 1f) {
                    onUpdateSettings { it.copy(autoEnemyIconDetectEnabled = !it.autoEnemyIconDetectEnabled) }
                })
                aiRow2.addView(makeToggle(s(R.string.ov_ai_weijian_short), settings.calibration.autoDetectWeijian, p, weight = 1f) {
                    onUpdateSettings { it.copy(calibration = it.calibration.copy(autoDetectWeijian = !it.calibration.autoDetectWeijian)) }
                })
                aiRow2.addView(makeToggle(s(R.string.ov_orb_badges), activeShowBadges, p, weight = 1f, marginEndDp = 0) {
                    onUpdateSettings { it.withShowOrbBadgesOnPathFor(it.activeGameProfile, !it.showOrbBadgesOnPathFor(it.activeGameProfile)) }
                })
                aiBody.addView(aiRow2)
            }
        }

        // Card 2 (Amber): Unified 6-Tier Swipe Speed Presets (Strictly Isolated per Game!)
        val activeSpeed = SwipeSpeedPreset.fromStepDurationMs(activeStepMs)
        val sSpeedSummary = if (isPad0) {
            "${LocaleHelper.speedLabel(lctx, activeSpeed)} · ${activeStepMs}${s(R.string.unit_ms)} · ${LocaleHelper.pad0TouchModeLabel(lctx, settings.pad0TouchMode)}"
        } else {
            "${LocaleHelper.speedLabel(lctx, activeSpeed)} · ${activeStepMs}${s(R.string.unit_ms)}"
        }
        addAccordionGroupCard(2, s(R.string.section_speed), sSpeedSummary, true, ACCENT_AMBER, p, R.string.help_speed_title, R.string.help_speed_body)?.let { spdBody ->
            populateSpeedPresetSection(spdBody, p)
        }

        // Card 3 (Teal): Interaction & Core Switches (1:1 parity with Launch App Settings Teal card!)
        val sInvLabel = invertSummaryLabel()
        val tosHoldOn = !isPadFamily && settings.holdReplanEnabled
        val s1Summary = buildList {
            if (activeTestMode) add(s(R.string.ov_preview_confirm))
            if (tosHoldOn) {
                val trig = s(if (settings.holdReplanNudge) R.string.mode_hold_trigger_nudge else R.string.mode_hold_trigger_inplace)
                add("${s(R.string.ov_hold)}($trig)")
            }
            if (sInvLabel != null) add(sInvLabel)
            if (activeDiag) add(s(R.string.ov_diag_move))
            if (!isPadFamily && settings.humanMode) add(s(R.string.mode_human_title).take(4))
        }.joinToString(" · ").ifEmpty { s(R.string.ov_card_none_set) }
        addAccordionGroupCard(3, s(R.string.section_modes), s1Summary, activeTestMode || tosHoldOn || sInvLabel != null || activeDiag, ACCENT_TEAL, p, R.string.help_modes_title, R.string.help_modes_body)?.let { swBody ->
            val swRow1 = hRow(bottomMarginDp = 4)
            swRow1.addView(makeToggle(s(R.string.ov_preview_confirm), activeTestMode, p, weight = 1f) {
                onUpdateSettings { it.withTestModeOnlyDrawFor(it.activeGameProfile, !it.testModeOnlyDrawFor(it.activeGameProfile)) }
            })
            swRow1.addView(makeToggle(s(R.string.ov_diag_move), activeDiag, p, weight = 1f, marginEndDp = if (isPadFamily) 0 else 4) {
                onUpdateSettings { it.withAllowDiagonalFor(it.activeGameProfile, !it.allowDiagonalFor(it.activeGameProfile)) }
            })
            if (!isPadFamily) {
                swRow1.addView(makeToggle(s(R.string.mode_human_title), settings.humanMode, p, weight = 1f, marginEndDp = 0) {
                    onUpdateSettings { it.copy(humanMode = !it.humanMode) }
                })
            }
            swBody.addView(swRow1)

            val swRow2 = hRow(bottomMarginDp = 4)
            swRow2.addView(makeToggle(s(R.string.mode_stop_title), activeShowStop, p, weight = 1f) {
                onUpdateSettings { it.withShowEmergencyStopFor(it.activeGameProfile, !it.showEmergencyStopFor(it.activeGameProfile)) }
            })
            swRow2.addView(makeToggle(s(R.string.mode_floating_record_title), activeShowRec, p, weight = 1f, marginEndDp = 0) {
                onUpdateSettings { it.withShowFloatingRecordButtonFor(it.activeGameProfile, !it.showFloatingRecordButtonFor(it.activeGameProfile)) }
            })
            swBody.addView(swRow2)

            swBody.addView(makeSubDivider(p))
            populateHoldAndInvertControls(swBody, p)

            if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.R) {
                swBody.addView(makeSubDivider(p))
                swBody.addView(makeSubLabel(s(R.string.capture_mode_title), p))
                val capRow = hRow(bottomMarginDp = 4)
                capRow.addView(
                    makeToggle(
                        s(R.string.capture_mode_a11y),
                        activeCaptureMode == CaptureMode.ACCESSIBILITY,
                        p,
                        weight = 1.25f,
                        marginEndDp = 4
                    ) {
                        onUpdateSettings { it.withCaptureModeFor(it.activeGameProfile, CaptureMode.ACCESSIBILITY) }
                    }
                )
                capRow.addView(
                    makeToggle(
                        s(R.string.capture_mode_media),
                        activeCaptureMode == CaptureMode.MEDIA_PROJECTION,
                        p,
                        weight = 0.85f,
                        marginEndDp = 0
                    ) {
                        onUpdateSettings { it.withCaptureModeFor(it.activeGameProfile, CaptureMode.MEDIA_PROJECTION) }
                    }
                )
                swBody.addView(capRow)
            }

            swBody.addView(makeSubDivider(p))
            swBody.addView(makeSubLabel(s(R.string.touch_engine_title), p))
            val teRow = hRow(bottomMarginDp = 3)
            TouchEngineMode.entries.forEachIndexed { idx, mode ->
                teRow.addView(
                    makeToggle(
                        LocaleHelper.touchEngineModeLabel(lctx, mode),
                        activeTouchMode == mode,
                        p,
                        weight = 1f,
                        marginEndDp = if (idx == TouchEngineMode.entries.lastIndex) 0 else 4
                    ) {
                        onUpdateSettings { it.withTouchEngineModeFor(it.activeGameProfile, mode) }
                    }
                )
            }
            swBody.addView(teRow)
            swBody.addView(
                TextView(context).apply {
                    text = LocaleHelper.activeTouchBackendLabel(lctx, activeTouchBackend, shizukuStatus)
                    textSize = 9.5f
                    setTextColor(
                        when (activeTouchBackend) {
                            ActiveTouchBackend.SHIZUKU -> if (p.isDark) Color.rgb(129, 199, 132) else Color.rgb(46, 125, 50)
                            ActiveTouchBackend.ACCESSIBILITY -> p.onSurfaceVariant
                            ActiveTouchBackend.NONE -> ACCENT_ROSE
                        }
                    )
                }
            )
        }

        // Card 4 (Rose): On-Device Training Collector Toggle (Strictly Per-Game!)
        val colStateText = s(if (activeCollector) R.string.ov_toggle_on else R.string.ov_toggle_off)
        val colSummary = s(R.string.ov_collector_toggle_fmt, colStateText, collectedTrainingSamples)
        addAccordionGroupCard(4, s(R.string.section_training_collector), colSummary, activeCollector, ACCENT_ROSE, p, R.string.help_training_collector_title, R.string.help_training_collector_body)?.let { colBody ->
            val cRow = hRow(bottomMarginDp = 0)
            cRow.addView(makeToggle(colSummary, activeCollector, p, weight = 1f, marginEndDp = 0) {
                onUpdateSettings { it.withTrainingDataCollectionFor(it.activeGameProfile, !it.trainingDataCollectionFor(it.activeGameProfile)) }
            })
            colBody.addView(cRow)
        }

        // Card 5 (Purple): Appearance, Theme, Language & Per-Game Floating Bar Layout/Dock
        val barLayoutLbl = s(if (activeBarVertical) R.string.floating_bar_vertical else R.string.floating_bar_horizontal)
        val barDockLbl = s(if (activeBarDockRight) R.string.floating_bar_dock_right else R.string.floating_bar_dock_left)
        val s2Summary = "${LocaleHelper.themeLabel(lctx, settings.themeMode)} · ${LocaleHelper.languageLabel(lctx, settings.language)} · $barLayoutLbl$barDockLbl"
        addAccordionGroupCard(5, s(R.string.section_appearance), s2Summary, true, ACCENT_PURPLE, p, R.string.help_appearance_title, R.string.help_appearance_body)?.let { appBody ->
            val themeRow = hRow(bottomMarginDp = 4)
            ThemeMode.entries.forEachIndexed { idx, tm ->
                themeRow.addView(makeToggle(LocaleHelper.themeLabel(lctx, tm), settings.themeMode == tm, p, weight = 1f, marginEndDp = if (idx == ThemeMode.entries.lastIndex) 0 else 4) {
                    onUpdateSettings { it.copy(themeMode = tm) }
                })
            }
            appBody.addView(themeRow)

            val langRow = hRow(bottomMarginDp = 5)
            AppLanguage.entries.forEachIndexed { idx, lang ->
                langRow.addView(makeToggle(LocaleHelper.languageLabel(lctx, lang), settings.language == lang, p, weight = 1f, marginEndDp = if (idx == AppLanguage.entries.lastIndex) 0 else 4) {
                    onUpdateSettings { it.copy(language = lang) }
                })
            }
            appBody.addView(langRow)

            appBody.addView(makeSubDivider(p))
            appBody.addView(makeSubLabel("${s(R.string.floating_bar_layout_title)} · ${s(R.string.floating_bar_dock_title)}", p))
            val barLayoutRow = hRow(bottomMarginDp = 4)
            barLayoutRow.addView(makeToggle(s(R.string.floating_bar_horizontal), !activeBarVertical, p, weight = 1f, marginEndDp = 4) {
                onUpdateSettings { it.withFloatingBarVerticalFor(it.activeGameProfile, false) }
            })
            barLayoutRow.addView(makeToggle(s(R.string.floating_bar_vertical), activeBarVertical, p, weight = 1f, marginEndDp = 0) {
                onUpdateSettings { it.withFloatingBarVerticalFor(it.activeGameProfile, true) }
            })
            appBody.addView(barLayoutRow)

            val barDockRow = hRow(bottomMarginDp = 0)
            barDockRow.addView(makeToggle(s(R.string.floating_bar_dock_left), !activeBarDockRight, p, weight = 1f, marginEndDp = 4) {
                onUpdateSettings {
                    it.withFloatingBarPositionFor(
                        profile = it.activeGameProfile,
                        dockRight = false,
                        posXRatio = -1f,
                        posYRatio = it.floatingBarPosYRatioFor(it.activeGameProfile)
                    )
                }
            })
            barDockRow.addView(makeToggle(s(R.string.floating_bar_dock_right), activeBarDockRight, p, weight = 1f, marginEndDp = 0) {
                onUpdateSettings {
                    it.withFloatingBarPositionFor(
                        profile = it.activeGameProfile,
                        dockRight = true,
                        posXRatio = -1f,
                        posYRatio = it.floatingBarPosYRatioFor(it.activeGameProfile)
                    )
                }
            })
            appBody.addView(barDockRow)
        }
    }

    /**
     * Unified Hold-and-Replan (TOS only: Master Toggle + Nested Trigger Mode) and 4-State Invert
     * Control Selector (strictly isolated per game) shared 1:1 between Tab 0, Tab 2, and Launch App.
     */
    private fun invertSummaryLabel(): String? {
        val profile = settings.activeGameProfile
        val ix = settings.invertDragXFor(profile)
        val iy = settings.invertDragYFor(profile)
        return when {
            ix && iy -> s(R.string.invert_xy)
            ix -> s(R.string.invert_x)
            iy -> s(R.string.invert_y)
            else -> null
        }
    }

    private fun populateHoldAndInvertControls(body: LinearLayout, p: OverlayPalette) {
        val profile = settings.activeGameProfile
        if (!profile.isPadFamily) {
            // Parent Master Toggle (TOS only — P&D uses dedicated Blind Board Sweep+Solve!)
            val holdMasterRow = hRow(bottomMarginDp = 4)
            holdMasterRow.addView(
                makeToggle(s(R.string.mode_hold_title), settings.holdReplanEnabled, p, weight = 1f, marginEndDp = 0) {
                    onUpdateSettings { it.copy(holdReplanEnabled = !it.holdReplanEnabled) }
                }
            )
            body.addView(holdMasterRow)

            // Nested Indented Bordered Child Card: Hold-Replan Trigger Mode
            val subBg = if (p.isDark) Color.rgb(26, 30, 38) else Color.rgb(245, 247, 250)
            val subBorder = if (settings.holdReplanEnabled) {
                Color.argb(if (p.isDark) 132 else 115, Color.red(ACCENT_TEAL), Color.green(ACCENT_TEAL), Color.blue(ACCENT_TEAL))
            } else {
                p.outline
            }
            val holdSubBox = LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                background = roundedBg(subBg, dp(8).toFloat(), subBorder)
                setPadding(dp(7), dp(5), dp(7), dp(6))
                alpha = if (settings.holdReplanEnabled) 1.0f else 0.55f
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply {
                    marginStart = dp(10)
                    bottomMargin = dp(4)
                }
            }
            holdSubBox.addView(
                TextView(context).apply {
                    text = s(R.string.mode_hold_trigger_label)
                    textSize = 9.2f
                    typeface = Typeface.DEFAULT_BOLD
                    setTextColor(if (settings.holdReplanEnabled) p.onSurface else p.onSurfaceVariant)
                    setPadding(dp(1), 0, dp(1), dp(4))
                }
            )
            val triggerRow = hRow(bottomMarginDp = 0)
            triggerRow.addView(
                makeToggle(s(R.string.mode_hold_trigger_inplace), !settings.holdReplanNudge, p, weight = 1f, marginEndDp = 4) {
                    onUpdateSettings { it.copy(holdReplanNudge = false) }
                }
            )
            triggerRow.addView(
                makeToggle(s(R.string.mode_hold_trigger_nudge), settings.holdReplanNudge, p, weight = 1f, marginEndDp = 0) {
                    onUpdateSettings { it.copy(holdReplanNudge = true) }
                }
            )
            holdSubBox.addView(triggerRow)
            body.addView(holdSubBox)

            body.addView(makeSubDivider(p))
        }
        val activeInvertX = settings.invertDragXFor(profile)
        val activeInvertY = settings.invertDragYFor(profile)
        body.addView(makeSubLabel(s(R.string.mode_invert_title), p))
        val invRow = hRow(bottomMarginDp = 0)
        val invertOpts = listOf(
            Triple(R.string.invert_off, false, false),
            Triple(R.string.invert_x_short, true, false),
            Triple(R.string.invert_y_short, false, true),
            Triple(R.string.invert_xy_short, true, true)
        )
        invertOpts.forEachIndexed { idx, (lblRes, ix, iy) ->
            invRow.addView(
                makeToggle(
                    s(lblRes),
                    activeInvertX == ix && activeInvertY == iy,
                    p,
                    weight = 1f,
                    marginEndDp = if (idx == invertOpts.lastIndex) 0 else 4
                ) {
                    onUpdateSettings { it.withInvertDragFor(it.activeGameProfile, ix, iy) }
                }
            )
        }
        body.addView(invRow)
    }

    /**
     * Unified 6-Tier Swipe Speed Grid (2 rows × 3 columns: 2s, 3s, 4s / 5s, 6s, 7s) + fine-tune SeekBar,
     * strictly isolated per GameProfile and shared across Tab 0 (Quick) and Tab 2 (Settings).
     */
    private fun populateSpeedPresetSection(body: LinearLayout, p: OverlayPalette) {
        val activeStepMs = settings.stepDurationMsFor(settings.activeGameProfile)
        val activeSpeed = SwipeSpeedPreset.fromStepDurationMs(activeStepMs)
        val msUnit = s(R.string.unit_ms)
        body.addView(makeSubLabel(s(R.string.speed_desc), p))

        val rows = SwipeSpeedPreset.entries.chunked(3)
        rows.forEachIndexed { rIdx, rowPresets ->
            val spdRow = hRow(bottomMarginDp = if (rIdx == rows.lastIndex) 3 else 3)
            rowPresets.forEachIndexed { idx, preset ->
                val sel = activeSpeed == preset
                val st = p.speedStyle(preset)
                val chip = TextView(context).apply {
                    text = "${LocaleHelper.speedLabel(lctx, preset)}\n${preset.stepDurationMs} $msUnit"
                    textSize = 9.5f
                    maxLines = 2
                    minHeight = 0
                    minimumHeight = 0
                    includeFontPadding = false
                    gravity = Gravity.CENTER
                    typeface = if (sel) Typeface.DEFAULT_BOLD else Typeface.DEFAULT
                    setLineSpacing(0f, 0.96f)
                    setPadding(dp(3), dp(2), dp(3), dp(2))
                    layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply {
                        marginEnd = if (idx == rowPresets.lastIndex) 0 else dp(3)
                    }
                    setOnClickListener {
                        onUpdateSettings { it.withStepDurationMsFor(it.activeGameProfile, preset.stepDurationMs) }
                    }
                }
                if (sel) styleChip(chip, st.bg, st.fg, st.stroke)
                else styleChip(chip, p.chipOffBg, p.chipOffText, p.chipOffStroke)
                spdRow.addView(chip)
            }
            body.addView(spdRow)
        }

        val fineLbl = TextView(context).apply {
            text = "$activeStepMs $msUnit"
            textSize = 9.5f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(ACCENT_AMBER)
        }
        body.addView(fineLbl)
        body.addView(SeekBar(context).apply {
            max = 100 // 20ms..120ms
            progress = (activeStepMs.toInt() - 20).coerceIn(0, 100)
            layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, dp(22))
            setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
                override fun onProgressChanged(sb: SeekBar?, prog: Int, fromUser: Boolean) {
                    fineLbl.text = "${20 + prog} $msUnit"
                }
                override fun onStartTrackingTouch(sb: SeekBar?) = Unit
                override fun onStopTrackingTouch(sb: SeekBar?) {
                    val v = (20 + (sb?.progress ?: 0)).toLong().coerceIn(20L, 120L)
                    onUpdateSettings { it.withStepDurationMsFor(it.activeGameProfile, v) }
                }
            })
        })

        if (settings.activeGameProfile == GameProfile.PAD0) {
            body.addView(makeSubDivider(p))
            if (activeTouchBackend == ActiveTouchBackend.SHIZUKU) {
                body.addView(
                    TextView(context).apply {
                        text = s(R.string.pad0_shizuku_active_banner)
                        textSize = 9.5f
                        typeface = Typeface.DEFAULT_BOLD
                        setTextColor(if (p.isDark) Color.rgb(129, 199, 132) else Color.rgb(46, 125, 50))
                        setPadding(0, 0, 0, dp(3))
                    }
                )
            }
            body.addView(makeSubLabel(s(R.string.pad0_touch_mode_label), p))
            val modeRow = hRow(bottomMarginDp = 4)
            Pad0TouchMode.entries.forEachIndexed { idx, mode ->
                modeRow.addView(
                    makeToggle(
                        LocaleHelper.pad0TouchModeLabel(lctx, mode),
                        settings.pad0TouchMode == mode,
                        p,
                        weight = 1f,
                        marginEndDp = if (idx == Pad0TouchMode.entries.lastIndex) 0 else 4
                    ) {
                        onUpdateSettings { it.copy(pad0TouchMode = mode) }
                    }
                )
            }
            body.addView(modeRow)
            val parkRow = hRow(bottomMarginDp = 0)
            parkRow.addView(
                makeToggle(
                    s(R.string.pad0_auto_park_title),
                    settings.pad0AutoParkBottomLeft,
                    p,
                    weight = 1f,
                    marginEndDp = 0
                ) {
                    onUpdateSettings { it.copy(pad0AutoParkBottomLeft = !it.pad0AutoParkBottomLeft) }
                }
            )
            body.addView(parkRow)
        }
    }

    // ==================== Visually Distinct Bordered Group Card Builders ====================
    private fun cardSurfaceColor(p: OverlayPalette): Int =
        if (p.isDark) Color.rgb(34, 38, 46) else Color.WHITE

    private fun cardHeaderTint(accent: Int, p: OverlayPalette): Int =
        Color.argb(if (p.isDark) 42 else 22, Color.red(accent), Color.green(accent), Color.blue(accent))

    private fun addStaticGroupCard(title: String, accentColor: Int, p: OverlayPalette): LinearLayout {
        val card = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            background = roundedBg(cardSurfaceColor(p), dp(10).toFloat(), p.outline)
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(8) }
        }
        val hdr = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            background = topRoundedBg(cardHeaderTint(accentColor, p), dp(9).toFloat())
            setPadding(dp(8), dp(5), dp(8), dp(5))
        }
        hdr.addView(View(context).apply {
            background = roundedBg(accentColor, dp(2).toFloat(), null)
            layoutParams = LinearLayout.LayoutParams(dp(3), dp(12)).apply { marginEnd = dp(6) }
        })
        hdr.addView(TextView(context).apply {
            text = title
            textSize = 10.5f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(accentColor)
        })
        card.addView(hdr)

        val body = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(8), dp(6), dp(8), dp(8))
        }
        card.addView(body)
        contentHost.addView(card)
        return body
    }

    private fun makeHelpCircleView(p: OverlayPalette, accent: Int, onClick: () -> Unit): TextView {
        val fg = accentFgFor(accent, p.isDark)
        val bg = Color.argb(if (p.isDark) 56 else 26, Color.red(accent), Color.green(accent), Color.blue(accent))
        return TextView(context).apply {
            text = "?"
            textSize = 9.5f
            typeface = Typeface.DEFAULT_BOLD
            gravity = Gravity.CENTER
            setTextColor(fg)
            background = GradientDrawable().apply {
                shape = GradientDrawable.OVAL
                setColor(bg)
                setStroke(dp(1), Color.argb(140, Color.red(fg), Color.green(fg), Color.blue(fg)))
            }
            layoutParams = LinearLayout.LayoutParams(dp(18), dp(18)).apply { marginEnd = dp(5) }
            setOnClickListener { onClick() }
        }
    }

    /**
     * Builds a clearly framed, color-accented, collapsible option group card.
     * Returns the inner body container when expanded, or null when collapsed.
     */
    private fun addAccordionGroupCard(
        cardId: Int,
        title: String,
        summaryText: String,
        highlighted: Boolean,
        accentColor: Int,
        p: OverlayPalette,
        helpTitleRes: Int = 0,
        helpBodyRes: Int = 0
    ): LinearLayout? {
        val isOpen = expandedCardByTab[activeTab] == cardId
        val borderColor = if (highlighted || isOpen) {
            Color.argb(if (p.isDark) 170 else 145, Color.red(accentColor), Color.green(accentColor), Color.blue(accentColor))
        } else {
            p.outline
        }
        val card = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            background = roundedBg(cardSurfaceColor(p), dp(10).toFloat(), borderColor)
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = dp(5) }
        }

        val hdr = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            background = if (isOpen) topRoundedBg(cardHeaderTint(accentColor, p), dp(9).toFloat())
            else roundedBg(cardHeaderTint(accentColor, p), dp(9).toFloat(), null)
            setPadding(dp(8), dp(4), dp(8), dp(4))
            setOnClickListener {
                // Exclusive single-open accordion: opening a drawer automatically collapses all other drawers in this tab!
                expandedCardByTab[activeTab] = if (isOpen) null else cardId
                rebuildContent(preserveScroll = false)
                onPanelHeightChanged?.invoke()
            }
        }
        // Colored vertical left accent strip
        val accentFg = accentFgFor(accentColor, p.isDark)
        hdr.addView(View(context).apply {
            background = roundedBg(accentFg, dp(2).toFloat(), null)
            layoutParams = LinearLayout.LayoutParams(dp(3), dp(14)).apply { marginEnd = dp(6) }
        })
        // Group title (wraps cleanly up to 2 lines, zero ellipsis)
        hdr.addView(TextView(context).apply {
            text = title
            textSize = 10.5f
            typeface = Typeface.DEFAULT_BOLD
            maxLines = 2
            setTextColor(if (p.isDark) Color.WHITE else p.onSurface)
            layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply {
                marginEnd = dp(6)
            }
        })
        // Flexible spacer pushes tight summary pill flush-right
        hdr.addView(View(context).apply {
            layoutParams = LinearLayout.LayoutParams(0, dp(1), 1f)
        })
        // Live tight summary badge on the right
        hdr.addView(TextView(context).apply {
            text = summaryText
            textSize = 9.2f
            typeface = if (highlighted) Typeface.DEFAULT_BOLD else Typeface.DEFAULT
            maxLines = 2
            maxWidth = dp(156)
            setPadding(dp(6), dp(2), dp(6), dp(2))
            if (highlighted) {
                setTextColor(accentFg)
                background = roundedBg(Color.argb(if (p.isDark) 64 else 28, Color.red(accentColor), Color.green(accentColor), Color.blue(accentColor)), dp(6).toFloat(), null)
            } else {
                setTextColor(p.onSurfaceVariant)
            }
            layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply {
                marginEnd = dp(5)
            }
        })
        // Circular (?) help trigger button on every single drawer!
        if (helpTitleRes != 0 && helpBodyRes != 0 && onShowDrawerHelp != null) {
            hdr.addView(makeHelpCircleView(p, accentColor) {
                onShowDrawerHelp.invoke(s(helpTitleRes), s(helpBodyRes))
            })
        }
        // Expand/collapse chevron
        hdr.addView(TextView(context).apply {
            text = if (isOpen) "▾" else "▸"
            textSize = 11f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(accentFg)
        })
        card.addView(hdr)

        if (!isOpen) {
            contentHost.addView(card)
            return null
        }

        // Thin divider separating header from body
        card.addView(View(context).apply {
            setBackgroundColor(Color.argb(if (p.isDark) 55 else 36, Color.red(accentColor), Color.green(accentColor), Color.blue(accentColor)))
            layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, dp(1))
        })

        val body = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(8), dp(6), dp(8), dp(8))
        }
        card.addView(body)
        contentHost.addView(card)
        return body
    }

    private fun makeSubDivider(p: OverlayPalette): View = View(context).apply {
        setBackgroundColor(Color.argb(if (p.isDark) 48 else 28, 128, 128, 128))
        layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, dp(1)).apply {
            topMargin = dp(4)
            bottomMargin = dp(4)
        }
    }

    private fun makeSubLabel(text: String, p: OverlayPalette): TextView = TextView(context).apply {
        this.text = text
        textSize = 9.5f
        typeface = Typeface.DEFAULT_BOLD
        setTextColor(p.onSurfaceVariant)
        setPadding(dp(1), 0, dp(1), dp(3))
    }

    // ==================== Shared Native View Helpers ====================
    private fun makeComputeSeekBar(currentValue: Int, p: OverlayPalette, liveLabel: TextView, onCommit: (Int) -> Unit): SeekBar {
        return SeekBar(context).apply {
            max = 28
            progress = ((currentValue - 40) / 20).coerceIn(0, 28)
            layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, dp(24)).apply { bottomMargin = dp(2) }
            setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
                override fun onProgressChanged(sb: SeekBar?, prog: Int, fromUser: Boolean) {
                    liveLabel.text = "${s(R.string.slider_beam)}: ${40 + prog * 20}"
                }
                override fun onStartTrackingTouch(sb: SeekBar?) = Unit
                override fun onStopTrackingTouch(sb: SeekBar?) {
                    onCommit(40 + (sb?.progress ?: 0) * 20)
                }
            })
        }
    }

    private fun makeStepperRow(valueText: String, p: OverlayPalette, onMinus: () -> Unit, onPlus: () -> Unit): LinearLayout {
        return hRow(bottomMarginDp = 4).apply {
            addView(makeChip("−", weight = 0.7f) { onMinus() }.also { styleChip(it, p.chipOffBg, p.onSurface, p.chipOffStroke) })
            addView(TextView(context).apply {
                text = valueText; textSize = 10.5f; typeface = Typeface.DEFAULT_BOLD; gravity = Gravity.CENTER; setTextColor(p.primary)
                layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.6f)
            })
            addView(makeChip("+", weight = 0.7f, marginEndDp = 0) { onPlus() }.also { styleChip(it, p.chipOffBg, p.onSurface, p.chipOffStroke) })
        }
    }

    private fun addInfoBanner(text: String, p: OverlayPalette) {
        contentHost.addView(TextView(context).apply {
            this.text = text; textSize = 9.5f; setTextColor(p.onPrimaryContainer)
            background = roundedBg(p.primaryContainer, dp(6).toFloat(), null)
            setPadding(dp(7), dp(3), dp(7), dp(3))
            layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply { bottomMargin = dp(6) }
        })
    }

    private fun hRow(bottomMarginDp: Int = 4): LinearLayout = LinearLayout(context).apply {
        orientation = LinearLayout.HORIZONTAL
        gravity = Gravity.CENTER_VERTICAL
        layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = dp(bottomMarginDp)
        }
    }

    private fun makeChip(label: String, padH: Int = 5, weight: Float = 0f, marginEndDp: Int = 4, onClick: () -> Unit): TextView = TextView(context).apply {
        text = label; textSize = 9.8f; maxLines = 2; setLineSpacing(0f, 1.04f); gravity = Gravity.CENTER; typeface = Typeface.DEFAULT_BOLD
        setPadding(dp(padH), dp(4), dp(padH), dp(4))
        layoutParams = if (weight > 0f) {
            LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, weight).apply { marginEnd = dp(marginEndDp) }
        } else {
            LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply { marginEnd = dp(marginEndDp) }
        }
        setOnClickListener { onClick() }
    }

    private fun resolveStrategyCardForIds(ids: Set<String>): Int? {
        val card1Ids = setOf(
            "min_distinct_elements", "require_elements", "require_enchanted_elements", "three_elements", "five_elements", "five_elements_enchanted",
            "elem_burst_shield", "max_element_orbs", "keep_element_at_least_one",
            "anti_first_wave", "forbid_all", "clear_all_element", "unmatchable_elements",
            "digital_orb_count", "first_wave_full_clear", "any_enchanted_orb_shield", "race_orb_shield",
            "forbid_race_orb_shield", "exact_elem_orbs_shield", "temp_balance_shield",
            "char_orb_first_wave", "starting_buoy_shield", "forbid_weakened_orb", "luminous_orb_shield"
        )
        val card2Ids = setOf(
            "puzzle_shield", "strict_puzzle", "loose_puzzle", "enchanted_puzzle",
            "cross_shield", "cross_shield_2", "cross_shield_3", "forbid_cross",
            "l_shape", "t_shape", "square_2x2", "square_3x3", "all_columns_ameliorate"
        )
        val card3Ids = setOf(
            "traffic_light", "zero_trail_burning", "trail_corrosion", "step_hurt_minimize", "char_orb_terrain", "weijian_burst"
        )
        val card4Ids = setOf("step_limit", "step_range", "exact_steps", "start_element_shield")
        val card0Ids = setOf(
            "min_combo", "max_combo", "min_first_combo", "min_first_elem_combo",
            "exact_combo", "exact_first_combo", "wave1_same_kind", "wave1_distinct_kind",
            "zero_combo", "odd_combo", "even_combo", "no_cascade",
            "same_combo_elements", "second_wave_combo", "same_elem_combos", "equal_pair_light_dark"
        )
        return when {
            ids.any { it in card1Ids } -> 1
            ids.any { it in card2Ids } -> 2
            ids.any { it in card3Ids } -> 3
            ids.any { it in card4Ids } -> 4
            ids.any { it in card0Ids } -> 0
            else -> null
        }
    }

    private fun makeToggle(
        label: String,
        selected: Boolean,
        p: OverlayPalette,
        weight: Float = 0f,
        marginEndDp: Int = 4,
        aiHighlighted: Boolean = false,
        onClick: () -> Unit
    ): TextView {
        val dispLabel = if (selected && aiHighlighted && !label.startsWith("✦")) "✦ $label" else label
        return makeChip(dispLabel, weight = weight, marginEndDp = marginEndDp, onClick = onClick).also {
            when {
                selected && aiHighlighted -> {
                    val aiBg = if (p.isDark) Color.rgb(20, 58, 68) else Color.rgb(224, 247, 250)
                    val aiFg = if (p.isDark) Color.rgb(156, 239, 248) else Color.rgb(0, 86, 98)
                    styleChip(it, aiBg, aiFg, Color.rgb(0, 188, 212))
                }
                selected -> styleChip(it, p.primaryContainer, p.onPrimaryContainer, p.primary)
                else -> styleChip(it, p.chipOffBg, p.chipOffText, p.chipOffStroke)
            }
        }
    }

    private fun makeElementBtn(
        elemIndex: Int,
        selected: Boolean,
        p: OverlayPalette,
        suffix: String = "",
        weight: Float = 1f,
        marginEndDp: Int = 3,
        aiHighlighted: Boolean = false,
        onClick: () -> Unit
    ): TextView {
        val baseLbl = LocaleHelper.elementLabel(lctx, elemIndex) + suffix
        val lbl = if (selected && aiHighlighted) "✦$baseLbl" else baseLbl
        val badgeCol = LocaleHelper.elementBadgeArgb(elemIndex)
        return makeChip(lbl, padH = 3, weight = weight, marginEndDp = marginEndDp, onClick = onClick).also {
            if (selected) {
                val stroke = if (aiHighlighted) Color.rgb(128, 236, 255) else badgeCol
                styleChip(it, badgeCol, Color.WHITE, stroke)
            } else {
                styleChip(it, p.chipOffBg, p.chipOffText, p.chipOffStroke)
            }
        }
    }

    private fun styleChip(view: TextView, bg: Int, fg: Int, stroke: Int?) {
        view.setTextColor(fg)
        view.background = roundedBg(bg, dp(7).toFloat(), stroke)
    }

    private fun roundedBg(fillColor: Int, radiusPx: Float, strokeColor: Int?) = GradientDrawable().apply {
        shape = GradientDrawable.RECTANGLE
        cornerRadius = radiusPx
        setColor(fillColor)
        if (strokeColor != null) setStroke(dp(1), strokeColor)
    }

    private fun topRoundedBg(fillColor: Int, radiusPx: Float) = GradientDrawable().apply {
        shape = GradientDrawable.RECTANGLE
        cornerRadii = floatArrayOf(radiusPx, radiusPx, radiusPx, radiusPx, 0f, 0f, 0f, 0f)
        setColor(fillColor)
    }

    private fun dp(v: Int): Int = (v * context.resources.displayMetrics.density).roundToInt()

    companion object {
        private val ACCENT_INDIGO = Color.rgb(63, 81, 181)
        private val ACCENT_TEAL = Color.rgb(0, 137, 123)
        private val ACCENT_AMBER = Color.rgb(230, 118, 0)
        private val ACCENT_CRIMSON = Color.rgb(211, 47, 47)
        private val ACCENT_BLUE = Color.rgb(25, 118, 210)
        private val ACCENT_PURPLE = Color.rgb(123, 31, 162)
        private val ACCENT_ROSE = Color.rgb(194, 24, 91)

        private fun accentFgFor(accent: Int, isDark: Boolean): Int {
            if (!isDark) return accent
            return when (accent) {
                ACCENT_INDIGO -> Color.rgb(174, 184, 255)
                ACCENT_TEAL -> Color.rgb(128, 203, 196)
                ACCENT_AMBER -> Color.rgb(255, 204, 128)
                ACCENT_CRIMSON -> Color.rgb(255, 171, 145)
                ACCENT_BLUE -> Color.rgb(144, 202, 249)
                ACCENT_PURPLE -> Color.rgb(223, 176, 255)
                ACCENT_ROSE -> Color.rgb(244, 143, 177)
                else -> Color.rgb(224, 230, 255)
            }
        }
    }
}
