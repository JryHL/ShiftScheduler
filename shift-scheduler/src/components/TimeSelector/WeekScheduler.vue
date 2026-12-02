<template>
  <div class="week-scheduler">
    <!-- ── toolbar ────────────────────────────────────────────── -->
    <header class="toolbar">
      <div class="brushes">
        <span class="label">Paint employees:</span>
        <button
          v-for="n in brushOptions"
          :key="n"
          type="button"
          class="brush"
          :class="{ active: brush === n }"
          :style="brushStyle(n)"
          @click="brush = n"
        >
          {{ n }}
        </button>
      </div>

      <div class="actions">
        <span class="hint">Drag to paint a rectangle · Right-drag erases</span>
        <span class="week-total">{{ formatHours(weekTotal) }} employee-hours</span>

        <!-- save status pill -->
        <span class="save-status" :class="saveState">
          <span class="dot"></span>{{ saveLabel }}
        </span>

        <button type="button" class="clear" :disabled="loading" @click="reload">
          Reload
        </button>
        <button type="button" class="clear" :disabled="loading" @click="clearAll">
          Clear week
        </button>
      </div>
    </header>

    <!-- ── grid ───────────────────────────────────────────────── -->
    <div class="scroller" :class="{ loading }">
      <div
        class="grid"
        :style="{ '--brush-preview': brushPreview }"
        @pointerdown="onPointerDown"
        @contextmenu.prevent
      >
        <!-- sticky header row -->
        <div class="corner"></div>
        <div v-for="(day, di) in DAYS" :key="day" class="day-header">
          <span class="day-name">{{ day }}</span>
          <span class="day-total">{{ formatHours(dayTotals[di]) }} h</span>
        </div>

        <!-- 96 rows × 7 day columns -->
        <template v-for="slot in SLOTS" :key="slot">
          <div class="time-label" :class="{ hour: (slot - 1) % 4 === 0 }">
            {{ (slot - 1) % 4 === 0 ? slotLabel(slot - 1) : '' }}
          </div>

          <div
            v-for="di in DAYS.length"
            :key="di"
            class="cell"
            :class="{
              'hour-end': slot % 4 === 0,
              weekend: di > 5,
              filled: schedule[di - 1][slot - 1] > 0
            }"
            :data-day="di - 1"
            :data-slot="slot - 1"
            :style="cellStyle(schedule[di - 1][slot - 1])"
          >
            {{ schedule[di - 1][slot - 1] || '' }}
          </div>
        </template>
      </div>

      <div v-if="loading" class="loading-overlay">
        <span class="spinner"></span> Loading schedule…
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, computed, watch, onMounted, onBeforeUnmount } from 'vue'

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
const SLOTS = 96 // 24 h × 4 blocks per hour
const DAY_COUNT = 7

/** schedule[dayIndex][slotIndex] = number of employees required */
const schedule = reactive(
  Array.from({ length: DAY_COUNT }, () => new Array(SLOTS).fill(0))
)

const brushOptions = [0, 1, 2, 3, 4, 5, 6, 7, 8]
const brush = ref(1)

/* ── remote state ────────────────────────────────────────────── */
const loading = ref(true)
const saveState = ref('idle') // 'idle' | 'saving' | 'saved' | 'error'
let hydrating = false         // true while applying a fetched payload
let saveTimer = null

/* ════════════════════════════════════════════════════════════════
   Dummy API — not implemented on the backend yet.
   Payload shape for BOTH directions:
     number[7][96]   (one entry per 15-min block, per day)
   Replace the bodies below with real fetch() calls.
   ════════════════════════════════════════════════════════════════ */
const API_BASE = 'http://127.0.0.1:8000/api/weekly-schedule'

async function apiLoadSchedule() {
  const res = await fetch(API_BASE)
  if (!res.ok) throw new Error(`GET ${API_BASE} → ${res.status}`)
  return res.json()
}

async function apiSaveSchedule(data) {
  const res = await fetch(API_BASE, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ schedule: data })
  })
  if (!res.ok) throw new Error(`PUT ${API_BASE} → ${res.status}`)
  return res.json()
}
/* ── hydrate from remote ─────────────────────────────────────── */
async function loadSchedule() {
  loading.value = true
  saveState.value = 'idle'
  try {
    const data = await apiLoadSchedule()
    const grid = data?.schedule ?? data   // accept both shapes
    hydrating = true
    for (let d = 0; d < DAY_COUNT; d++) {
        for (let s = 0; s < SLOTS; s++) {
            schedule[d][s] = Number(grid?.[d]?.[s]) || 0
        }
    }
    // wait a tick so the deep watcher flushes before we re-enable saves
    await Promise.resolve()
  } catch (err) {
    console.error('[api] load failed', err)
    saveState.value = 'error'
  } finally {
    hydrating = false
    loading.value = false
  }
}

async function reload() {
  flushSave.cancel()
  await loadSchedule()
}

/* ── debounced autosave ──────────────────────────────────────── */
function serialize() {
  // plain number[7][96] — detach from the reactive proxy
  return schedule.map(col => [...col])
}

async function flushSave() {
  saveTimer = null
  saveState.value = 'saving'
  try {
    await apiSaveSchedule(serialize())
    saveState.value = 'saved'
  } catch (err) {
    console.error('[api] save failed', err)
    saveState.value = 'error'
  }
}
flushSave.cancel = () => {
  if (saveTimer) {
    clearTimeout(saveTimer)
    saveTimer = null
  }
}

watch(
  schedule,
  () => {
    if (hydrating) return
    flushSave.cancel()
    saveState.value = 'saving' // optimistic — show activity immediately
    saveTimer = setTimeout(flushSave, 600)
  },
  { deep: true }
)

const saveLabel = computed(() => {
  switch (saveState.value) {
    case 'saving': return 'Saving…'
    case 'saved': return 'Saved'
    case 'error': return 'Save failed'
    default: return loading.value ? 'Loading…' : 'Idle'
  }
})

/* ── drag state (intentionally non-reactive) ─────────────────── */
let dragActive = false
let anchor = null
let paintValue = 0
let snapshot = null
let prevBox = null

/* ── formatting helpers ──────────────────────────────────────── */
function slotLabel(index) {
  const h = Math.floor(index / 4)
  const m = (index % 4) * 15
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`
}

function formatHours(h) {
  return Number.isInteger(h) ? String(h) : h.toFixed(2).replace(/0+$/, '')
}

/* ── colour scale ────────────────────────────────────────────── */
function cellStyle(value) {
  if (!value) return {}
  const alpha = Math.min(0.16 + value * 0.14, 0.95)
  return {
    background: `rgba(37, 99, 235, ${alpha})`,
    color: value >= 4 ? '#fff' : '#1e3a8a'
  }
}

function brushStyle(value) {
  return value === 0 ? {} : cellStyle(value)
}

const brushPreview = computed(() =>
  brush.value === 0
    ? 'rgba(148, 163, 184, 0.25)'
    : `rgba(37, 99, 235, ${Math.min(0.16 + brush.value * 0.14, 0.95) * 0.45})`
)

/* ── totals ──────────────────────────────────────────────────── */
const dayTotals = computed(() =>
  schedule.map(col => col.reduce((sum, v) => sum + v, 0) / 4)
)

const weekTotal = computed(() => dayTotals.value.reduce((a, b) => a + b, 0))

/* ── bounding-box helpers ────────────────────────────────────── */
function normalizeBox(a, b) {
  return {
    minDay: Math.min(a.day, b.day),
    maxDay: Math.max(a.day, b.day),
    minSlot: Math.min(a.slot, b.slot),
    maxSlot: Math.max(a.slot, b.slot)
  }
}

function inBox(box, d, s) {
  return d >= box.minDay && d <= box.maxDay && s >= box.minSlot && s <= box.maxSlot
}

function applyBox(newBox) {
  if (prevBox) {
    for (let d = prevBox.minDay; d <= prevBox.maxDay; d++) {
      for (let s = prevBox.minSlot; s <= prevBox.maxSlot; s++) {
        if (!inBox(newBox, d, s)) schedule[d][s] = snapshot[d][s]
      }
    }
  }
  for (let d = newBox.minDay; d <= newBox.maxDay; d++) {
    for (let s = newBox.minSlot; s <= newBox.maxSlot; s++) {
      schedule[d][s] = paintValue
    }
  }
  prevBox = newBox
}

/* ── pointer handling ────────────────────────────────────────── */
function cellFromEvent(e) {
  const el = e.target?.closest?.('[data-day]')
  return el ? { day: Number(el.dataset.day), slot: Number(el.dataset.slot) } : null
}

function onPointerDown(e) {
  if (loading.value) return
  if (e.button !== 0 && e.button !== 2) return
  const cell = cellFromEvent(e)
  if (!cell) return

  e.preventDefault()
  dragActive = true
  paintValue = e.button === 2 ? 0 : brush.value
  anchor = cell
  snapshot = schedule.map(col => [...col])
  prevBox = null

  applyBox(normalizeBox(anchor, anchor))

  window.addEventListener('pointermove', onPointerMove)
  window.addEventListener('pointerup', onPointerUp)
  window.addEventListener('pointercancel', onPointerUp)
}

function onPointerMove(e) {
  if (!dragActive) return
  const cell = cellFromEvent(e)
  if (!cell) return
  applyBox(normalizeBox(anchor, cell))
}

function onPointerUp() {
  dragActive = false
  anchor = null
  snapshot = null
  prevBox = null
  window.removeEventListener('pointermove', onPointerMove)
  window.removeEventListener('pointerup', onPointerUp)
  window.removeEventListener('pointercancel', onPointerUp)
}

function clearAll() {
  for (const column of schedule) column.fill(0)
}

/* ── lifecycle ───────────────────────────────────────────────── */
onMounted(loadSchedule)

onBeforeUnmount(() => {
  flushSave.cancel()
  // best-effort final flush on unmount
  if (saveState.value === 'saving') flushSave()
  window.removeEventListener('pointermove', onPointerMove)
  window.removeEventListener('pointerup', onPointerUp)
  window.removeEventListener('pointercancel', onPointerUp)
})
</script>

<style scoped>
.week-scheduler {
  font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif;
  color: #0f172a;
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 16px;
  background: #f8fafc;
  border-radius: 12px;
  max-width: 1100px;
  margin: 0 auto;
}

/* ── toolbar ─────────────────────────────────────────────── */
.toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.brushes {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.label {
  font-size: 13px;
  font-weight: 600;
  color: #475569;
  margin-right: 2px;
}

.brush {
  width: 32px;
  height: 32px;
  display: grid;
  place-items: center;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  background: #fff;
  color: #334155;
  font: inherit;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  transition: transform 0.08s ease, box-shadow 0.08s ease;
}
.brush:hover { transform: translateY(-1px); }
.brush.active { box-shadow: 0 0 0 2px #f8fafc, 0 0 0 4px #0f172a; }

.actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
}
.hint { font-size: 12px; color: #64748b; }
.week-total {
  font-size: 12px;
  font-weight: 600;
  color: #334155;
  font-variant-numeric: tabular-nums;
}

/* save status pill */
.save-status {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 600;
  color: #475569;
  padding: 4px 10px 4px 8px;
  border-radius: 999px;
  background: #f1f5f9;
  border: 1px solid #e2e8f0;
  min-width: 86px;
}
.save-status .dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #94a3b8;
  flex: none;
}
.save-status.saving { color: #92400e; background: #fef3c7; border-color: #fde68a; }
.save-status.saving .dot { background: #f59e0b; animation: pulse 1s ease-in-out infinite; }
.save-status.saved  { color: #166534; background: #dcfce7; border-color: #bbf7d0; }
.save-status.saved .dot { background: #22c55e; }
.save-status.error  { color: #991b1b; background: #fee2e2; border-color: #fecaca; }
.save-status.error .dot { background: #ef4444; }

@keyframes pulse {
  0%, 100% { opacity: 1; }
  50%      { opacity: 0.3; }
}

.clear {
  font: inherit;
  font-size: 13px;
  font-weight: 600;
  color: #334155;
  padding: 7px 12px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  background: #fff;
  cursor: pointer;
}
.clear:hover:not(:disabled) { background: #f1f5f9; }
.clear:disabled { opacity: 0.5; cursor: not-allowed; }

/* ── scroll container ────────────────────────────────────── */
.scroller {
  position: relative;
  max-height: 70vh;
  overflow: auto;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  background: #fff;
}
.scroller.loading .grid {
  opacity: 0.55;
  pointer-events: none;
}

.loading-overlay {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  font-size: 13px;
  font-weight: 600;
  color: #334155;
  background: rgba(248, 250, 252, 0.55);
  backdrop-filter: blur(1px);
  z-index: 5;
}
.spinner {
  width: 16px;
  height: 16px;
  border-radius: 50%;
  border: 2px solid #cbd5e1;
  border-top-color: #2563eb;
  animation: spin 0.7s linear infinite;
}
@keyframes spin { to { transform: rotate(360deg); } }

.grid {
  display: grid;
  grid-template-columns: 60px repeat(7, minmax(70px, 1fr));
  min-width: 640px;
  cursor: crosshair;
  user-select: none;
  -webkit-user-select: none;
  touch-action: none;
}

/* ── header ──────────────────────────────────────────────── */
.corner,
.day-header {
  position: sticky;
  top: 0;
  z-index: 3;
  background: #fff;
  border-bottom: 1px solid #cbd5e1;
}
.corner { left: 0; z-index: 4; }
.day-header {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 1px;
  padding: 6px 4px;
  border-left: 1px solid #f1f5f9;
}
.day-name { font-size: 13px; font-weight: 700; }
.day-total {
  font-size: 11px;
  color: #64748b;
  font-variant-numeric: tabular-nums;
}

/* ── time gutter ─────────────────────────────────────────── */
.time-label {
  position: sticky;
  left: 0;
  z-index: 2;
  height: 16px;
  padding-right: 6px;
  box-sizing: border-box;
  background: #fff;
  border-right: 1px solid #e2e8f0;
  font-size: 10px;
  line-height: 15px;
  text-align: right;
  color: #94a3b8;
  font-variant-numeric: tabular-nums;
}
.time-label.hour { color: #475569; font-weight: 600; }

/* ── cells ───────────────────────────────────────────────── */
.cell {
  height: 16px;
  box-sizing: border-box;
  display: flex;
  align-items: center;
  justify-content: center;
  border-bottom: 1px solid #f1f5f9;
  border-left: 1px solid #f8fafc;
  font-size: 9.5px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  color: transparent;
}
.cell.weekend { background: #fcfdff; }
.cell.hour-end { border-bottom-color: #e2e8f0; }

.cell:hover {
  position: relative;
  z-index: 1;
  outline: 1px solid #0f172a;
  outline-offset: -1px;
}
.cell:not(.filled):hover { background: var(--brush-preview); }
</style>
