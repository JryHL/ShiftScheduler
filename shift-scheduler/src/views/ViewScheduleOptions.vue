<template>
  <div class="alternatives-viewer">
    <!-- ── toolbar ───────────────────────────────────────────── -->
    <header class="toolbar">
      <div class="toolbar-left">
        <h2>Schedule Alternatives</h2>
        <span v-if="alternatives.length" class="alt-count">
          {{ alternatives.length }} stored
        </span>
      </div>

      <div class="toolbar-right">
        <label class="inline-field">
          <span>Count</span>
          <input
            v-model.number="generateCount"
            type="number"
            min="1"
            max="10"
            :disabled="generating"
            class="count-input"
          />
        </label>
        <button
          type="button"
          class="btn primary"
          :disabled="generating || !canGenerate"
          @click="generate"
        >
          {{ generating ? `Generating… ${jobElapsed}s` : 'Generate' }}
        </button>
      </div>
    </header>

    <!-- job banner -->
    <div v-if="job" class="job-banner" :class="job.status">
      <span v-if="job.status === 'queued'">Queued…</span>
      <span v-else-if="job.status === 'running'">
        <span class="spinner"></span>
        Generating {{ generateCount }} alternative(s) · {{ jobElapsed }}s
      </span>
      <span v-else-if="job.status === 'done'">
        Done — {{ job.alternativeIds.length }} alternative(s) saved
        <button class="link" @click="dismissJob">Dismiss</button>
      </span>
      <span v-else-if="job.status === 'error'">
        <strong>Generation failed:</strong> {{ job.error }}
        <button class="link" @click="dismissJob">Dismiss</button>
      </span>
    </div>

    <div class="layout">
      <!-- ── sidebar ─────────────────────────────────────────── -->
      <aside class="sidebar">
        <div class="sidebar-header">
          <span>Stored alternatives</span>
          <button
            v-if="alternatives.length"
            type="button"
            class="link"
            :disabled="loadingList"
            @click="loadAlternatives"
          >Refresh</button>
        </div>

        <ul class="alt-list">
          <li
            v-for="alt in sortedAlternatives"
            :key="alt.id"
            class="alt-item"
            :class="{ active: alt.id === selectedId }"
            @click="selectAlternative(alt.id)"
          >
            <div class="alt-meta">
              <span class="alt-title">Alternative #{{ alt.id }}</span>
              <span class="alt-loss">Loss {{ formatInt(alt.loss) }}</span>
            </div>
            <div class="alt-stats">
              <span class="stat deficit" :title="`${alt.staffingInsufficiencies} block(s) understaffed`">
                {{ alt.staffingInsufficiencies }} deficit
              </span>
              <span class="stat under" :title="`${formatNum(alt.staffInsufficientHrs)} h under target`">
                −{{ formatNum(alt.staffInsufficientHrs) }} h
              </span>
              <span class="stat over" :title="`${formatNum(alt.staffOverages)} h over target`">
                +{{ formatNum(alt.staffOverages) }} h
              </span>
            </div>
            <div class="alt-time">{{ formatTime(alt.createdAt) }}</div>
            <button
              type="button"
              class="delete"
              title="Delete alternative"
              @click.stop="deleteAlternative(alt.id)"
            >×</button>
          </li>
          <li v-if="!alternatives.length && !loadingList" class="empty">
            No alternatives yet.<br />Click “Generate” to create some.
          </li>
          <li v-if="loadingList && !alternatives.length" class="empty">Loading…</li>
        </ul>
      </aside>

      <!-- ── detail ──────────────────────────────────────────── -->
      <main class="detail">
        <div v-if="!selected && !loadingDetail" class="empty-detail">
          <p>Select an alternative from the list, or generate new ones.</p>
        </div>

        <div v-else-if="loadingDetail" class="empty-detail">
          <p>Loading alternative…</p>
        </div>

        <template v-else-if="selected">
          <!-- metric cards -->
          <section class="metrics">
            <div class="metric">
              <span class="metric-label">Loss</span>
              <span class="metric-value">{{ formatInt(selected.loss) }}</span>
            </div>
            <div class="metric">
              <span class="metric-label">Understaffed blocks</span>
              <span class="metric-value">{{ selected.staffingInsufficiencies }}</span>
            </div>
            <div class="metric">
              <span class="metric-label">Hours under target</span>
              <span class="metric-value">{{ formatNum(selected.staffInsufficientHrs) }} h</span>
            </div>
            <div class="metric">
              <span class="metric-label">Hours over target</span>
              <span class="metric-value">{{ formatNum(selected.staffOverages) }} h</span>
            </div>
            <div class="metric">
              <span class="metric-label">Seed</span>
              <span class="metric-value small">{{ selected.seed }}</span>
            </div>
            <div class="metric">
              <span class="metric-label">Created</span>
              <span class="metric-value small">{{ formatTime(selected.createdAt) }}</span>
            </div>
          </section>

          <!-- view toggle -->
          <div class="view-tabs">
            <button
              type="button"
              class="tab"
              :class="{ active: viewMode === 'coverage' }"
              @click="viewMode = 'coverage'"
            >Coverage</button>
            <button
              type="button"
              class="tab"
              :class="{ active: viewMode === 'employee' }"
              @click="viewMode = 'employee'"
            >Per employee</button>
            <button
              type="button"
              class="tab"
              :class="{ active: viewMode === 'table' }"
              @click="viewMode = 'table'"
            >Table</button>

            <div class="tab-spacer"></div>

            <div v-if="viewMode === 'coverage'" class="legend">
              <span><span class="swatch deficit3"></span>3+ short</span>
              <span><span class="swatch deficit1"></span>short</span>
              <span><span class="swatch met"></span>met</span>
              <span><span class="swatch over"></span>unneeded</span>
            </div>
            <div v-else-if="viewMode === 'employee'" class="legend">
              <span><span class="swatch shift"></span>shift</span>
              <span><span class="swatch need"></span>needed</span>
              <span><span class="swatch shift need"></span>both</span>
            </div>
            <div v-else class="legend note">
              Assumes each day’s shift is contiguous.
            </div>
          </div>

          <!-- coverage grid -->
          <div v-if="viewMode === 'coverage'" class="scroller">
            <div class="grid">
              <div class="corner"></div>
              <div v-for="(day, di) in DAYS" :key="day" class="day-header">
                <span class="day-name">{{ day }}</span>
                <span
                  class="day-stat"
                  :class="dayStats[di]?.deficitBlocks ? 'deficit' : 'ok'"
                >{{ dayStatLabel(di) }}</span>
              </div>

              <template v-for="slot in SLOTS" :key="slot">
                <div class="time-label" :class="{ hour: (slot - 1) % 4 === 0 }">
                  {{ (slot - 1) % 4 === 0 ? slotLabel(slot - 1) : '' }}
                </div>
                <div
                  v-for="dayIdx in 7"
                  :key="dayIdx"
                  class="cell"
                  :class="coverageClass(dayIdx - 1, slot - 1)"
                  :title="coverageTooltip(dayIdx - 1, slot - 1)"
                >
                  {{ coverageLabel(dayIdx - 1, slot - 1) }}
                </div>
              </template>
            </div>
          </div>

          <!-- per-employee grid -->
          <div v-else-if="viewMode === 'employee'" class="employee-view">
            <div class="employee-selector">
              <button
                v-for="emp in selected.scheduleData.employees"
                :key="emp.id"
                type="button"
                class="emp-chip"
                :class="{ active: emp.id === viewingEmployeeId }"
                @click="viewingEmployeeId = emp.id"
              >
                {{ emp.name || 'Unnamed' }}
                <span class="emp-hours">{{ employeeHours(emp) }} h</span>
              </button>
            </div>

            <div v-if="viewingEmployee" class="scroller">
              <div class="grid">
                <div class="corner"></div>
                <div v-for="(day, di) in DAYS" :key="day" class="day-header">
                  <span class="day-name">{{ day }}</span>
                  <span class="day-stat">{{ employeeDayHours(viewingEmployee, di) }} h</span>
                </div>

                <template v-for="slot in SLOTS" :key="slot">
                  <div class="time-label" :class="{ hour: (slot - 1) % 4 === 0 }">
                    {{ (slot - 1) % 4 === 0 ? slotLabel(slot - 1) : '' }}
                  </div>
                  <div
                    v-for="dayIdx in 7"
                    :key="dayIdx"
                    class="cell"
                    :class="employeeCellClass(viewingEmployee, dayIdx - 1, slot - 1)"
                  ></div>
                </template>
              </div>
            </div>
            <div v-else class="empty-detail">
              <p>No employees in this alternative.</p>
            </div>
          </div>

          <!-- table view -->
          <div v-else-if="viewMode === 'table'" class="table-scroller">
            <div v-if="!selected.scheduleData.employees.length" class="empty-detail">
              <p>No employees in this alternative.</p>
            </div>

            <table v-else class="shift-table">
              <thead>
                <tr>
                  <th class="col-name">Employee</th>
                  <th v-for="day in DAYS" :key="day">{{ day }}</th>
                  <th class="col-total">Total</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="emp in selected.scheduleData.employees"
                  :key="emp.id"
                >
                  <td class="col-name">{{ emp.name || 'Unnamed employee' }}</td>
                  <td v-for="(dayArr, di) in emp.days" :key="di">
                    <template v-if="shiftInfo(dayArr)">
                      <span class="shift-time">
                        {{ formatShiftRange(shiftInfo(dayArr)) }}
                      </span>
                      <span class="shift-hours">
                        {{ formatNum(shiftInfo(dayArr).hours) }} h
                        <span
                          v-if="!shiftInfo(dayArr).contiguous"
                          class="shift-cell-warn"
                          title="Non-contiguous shift — only first and last block are shown"
                        >⚠</span>
                      </span>
                    </template>
                    <span v-else class="off">OFF</span>
                  </td>
                  <td class="col-total">{{ employeeTotalHours(emp) }} h</td>
                </tr>
              </tbody>
              <tfoot>
                <tr>
                  <td class="col-name">Scheduled</td>
                  <td
                    v-for="(hours, di) in dayScheduledHours"
                    :key="di"
                    class="foot-value"
                  >{{ hours }} h</td>
                  <td class="col-total foot-value">{{ totalScheduledHours }} h</td>
                </tr>
                <tr class="required-row">
                  <td class="col-name">Required</td>
                  <td
                    v-for="(hours, di) in dayRequiredHours"
                    :key="di"
                    class="foot-value"
                  >{{ hours }} h</td>
                  <td class="col-total foot-value">{{ totalRequiredHours }} h</td>
                </tr>
              </tfoot>
            </table>
          </div>
        </template>
      </main>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
const SLOTS = 96
const SLOT_HOURS = 0.25
const API_BASE = 'http://127.0.0.1:8000/api/schedule-alternatives'
const POLL_INTERVAL = 1000

/* ── state ───────────────────────────────────────────── */
const alternatives = ref([])
const loadingList = ref(false)
const loadingDetail = ref(false)
const selectedId = ref(null)
const selected = ref(null)

const generateCount = ref(3)
const generating = ref(false)
const job = ref(null)
const jobStartedAt = ref(null)
const jobElapsed = ref(0)

const viewMode = ref('coverage')
const viewingEmployeeId = ref(null)

let pollTimer = null
let elapsedTimer = null

/* ── sorted + derived ────────────────────────────────── */
const sortedAlternatives = computed(() =>
  [...alternatives.value].sort((a, b) => a.loss - b.loss)
)

const canGenerate = computed(() => {
  const n = Number(generateCount.value)
  return Number.isInteger(n) && n >= 1 && n <= 10
})

const viewingEmployee = computed(() => {
  if (!selected.value || viewingEmployeeId.value == null) return null
  return selected.value.scheduleData.employees.find(
    e => e.id === viewingEmployeeId.value
  ) ?? null
})

const coverageGrid = computed(() => {
  if (!selected.value) return null
  const req = selected.value.scheduleData.requirements
  const emps = selected.value.scheduleData.employees
  const grid = Array.from({ length: 7 }, () =>
    Array.from({ length: SLOTS }, () => ({ req: 0, scheduled: 0, deficit: 0 }))
  )
  for (let d = 0; d < 7; d++) {
    for (let s = 0; s < SLOTS; s++) {
      const r = req[d]?.[s] ?? 0
      let sched = 0
      for (const e of emps) if (e.days[d]?.[s]) sched++
      grid[d][s] = { req: r, scheduled: sched, deficit: Math.max(0, r - sched) }
    }
  }
  return grid
})

const dayStats = computed(() => {
  if (!coverageGrid.value) return []
  return coverageGrid.value.map(day => {
    let totalBlocks = 0
    let needSum = 0
    let haveSum = 0
    let deficitBlocks = 0
    for (const c of day) {
      if (c.req > 0) {
        totalBlocks++
        needSum += c.req
        haveSum += Math.min(c.req, c.scheduled)
      }
      if (c.deficit > 0) deficitBlocks++
    }
    const pct = totalBlocks === 0 ? null : Math.round((haveSum / needSum) * 100)
    return { pct, deficitBlocks, totalBlocks }
  })
})

/* table-derived totals */
const dayScheduledHours = computed(() => {
  if (!selected.value) return []
  return DAYS.map((_, di) => {
    let count = 0
    for (const emp of selected.value.scheduleData.employees) {
      for (const v of emp.days[di]) if (v) count++
    }
    return formatNum(count * SLOT_HOURS)
  })
})

const dayRequiredHours = computed(() => {
  if (!selected.value) return []
  return DAYS.map((_, di) => {
    let sum = 0
    for (const r of selected.value.scheduleData.requirements[di]) sum += r
    return formatNum(sum * SLOT_HOURS)
  })
})

const totalScheduledHours = computed(() => {
  if (!selected.value) return '0'
  let count = 0
  for (const emp of selected.value.scheduleData.employees) {
    for (const day of emp.days) for (const v of day) if (v) count++
  }
  return formatNum(count * SLOT_HOURS)
})

const totalRequiredHours = computed(() => {
  if (!selected.value) return '0'
  let sum = 0
  for (const day of selected.value.scheduleData.requirements) {
    for (const r of day) sum += r
  }
  return formatNum(sum * SLOT_HOURS)
})

/* ── formatting helpers ──────────────────────────────── */
function formatInt(n) {
  const v = Number(n)
  return Number.isFinite(v) ? Math.round(v).toLocaleString() : '—'
}

function formatNum(n) {
  const v = Number(n)
  if (!Number.isFinite(v)) return '—'
  return v.toFixed(2).replace(/\.?0+$/, '')
}

function formatTime(iso) {
  if (!iso) return ''
  try {
    return new Date(iso).toLocaleString(undefined, {
      month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit'
    })
  } catch {
    return iso
  }
}

function slotLabel(index) {
  const h = Math.floor(index / 4)
  const m = (index % 4) * 15
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`
}

/** Convert a slot boundary index (0–96) to a 12-hour clock string. */
function formatTime12(slotIdx) {
  const totalMin = slotIdx * 15
  const h = Math.floor(totalMin / 60) % 24
  const m = totalMin % 60
  const period = h < 12 ? 'AM' : 'PM'
  const h12 = h === 0 ? 12 : h > 12 ? h - 12 : h
  return `${h12}:${String(m).padStart(2, '0')} ${period}`
}

/**
 * Returns null if the day has no shift; otherwise
 * { first, last, count, hours, contiguous }.
 * Contiguity assumption is per the brief; the flag only powers a small
 * warning glyph so an unusual schedule doesn't silently render wrong.
 */
function shiftInfo(dayArr) {
  const first = dayArr.indexOf(1)
  if (first === -1) return null
  let last = -1
  let count = 0
  for (let i = 0; i < dayArr.length; i++) {
    if (dayArr[i] === 1) { last = i; count++ }
  }
  return {
    first,
    last,
    count,
    hours: count * SLOT_HOURS,
    contiguous: last - first + 1 === count
  }
}

function formatShiftRange(info) {
  if (!info) return 'OFF'
  // End boundary is exclusive: the shift ends when slot `last + 1` begins.
  return `${formatTime12(info.first)} – ${formatTime12(info.last + 1)}`
}

function employeeTotalHours(emp) {
  let count = 0
  for (const day of emp.days) for (const v of day) if (v) count++
  return formatNum(count * SLOT_HOURS)
}

/* ── coverage helpers ────────────────────────────────── */
function coverageClass(di, slot) {
  const c = coverageGrid.value?.[di]?.[slot]
  if (!c) return ''
  if (c.deficit >= 3) return 'deficit3'
  if (c.deficit === 2) return 'deficit2'
  if (c.deficit === 1) return 'deficit1'
  if (c.req > 0) return 'met'
  if (c.scheduled > 0) return 'over'
  return ''
}

function coverageLabel(di, slot) {
  const c = coverageGrid.value?.[di]?.[slot]
  return c && c.deficit > 0 ? `−${c.deficit}` : ''
}

function coverageTooltip(di, slot) {
  const c = coverageGrid.value?.[di]?.[slot]
  if (!c) return ''
  const def = c.deficit > 0 ? ` · ${c.deficit} short` : ''
  return `${DAYS[di]} ${slotLabel(slot)} — need ${c.req}, have ${c.scheduled}${def}`
}

function dayStatLabel(di) {
  const st = dayStats.value[di]
  if (!st || st.totalBlocks === 0) return '—'
  const parts = [`${st.pct}%`]
  if (st.deficitBlocks) parts.push(`${st.deficitBlocks} blk`)
  return parts.join(' · ')
}

/* ── per-employee helpers ────────────────────────────── */
function employeeHours(emp) {
  let count = 0
  for (const day of emp.days) for (const v of day) if (v) count++
  return formatNum(count * SLOT_HOURS)
}

function employeeDayHours(emp, di) {
  const day = emp.days[di]
  let count = 0
  for (const v of day) if (v) count++
  return formatNum(count * SLOT_HOURS)
}

function employeeCellClass(emp, di, slot) {
  const hasShift = emp.days[di][slot] === 1
  const needed = (selected.value?.scheduleData.requirements[di][slot] ?? 0) > 0
  if (hasShift && needed) return 'shift need'
  if (hasShift) return 'shift'
  if (needed) return 'need'
  return ''
}

/* ── API helpers ─────────────────────────────────────── */
async function apiList() {
  const res = await fetch(API_BASE)
  if (!res.ok) throw new Error(`GET ${API_BASE} → ${res.status}`)
  return res.json()
}

async function apiGenerate(count) {
  const res = await fetch(`${API_BASE}/generate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ count })
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || `POST ${API_BASE}/generate → ${res.status}`)
  }
  return res.json()
}

async function apiGetJob(jobId) {
  const res = await fetch(`${API_BASE}/jobs/${jobId}`)
  if (!res.ok) throw new Error(`GET jobs/${jobId} → ${res.status}`)
  return res.json()
}

async function apiGetAlternative(id) {
  const res = await fetch(`${API_BASE}/${id}`)
  if (!res.ok) throw new Error(`GET ${API_BASE}/${id} → ${res.status}`)
  return res.json()
}

async function apiDelete(id) {
  const res = await fetch(`${API_BASE}/${id}`, { method: 'DELETE' })
  if (!res.ok && res.status !== 404) throw new Error(`DELETE → ${res.status}`)
}

/* ── orchestration ───────────────────────────────────── */
async function loadAlternatives() {
  loadingList.value = true
  try {
    alternatives.value = await apiList()
    if (!selectedId.value && sortedAlternatives.value.length) {
      selectAlternative(sortedAlternatives.value[0].id)
    } else if (selectedId.value &&
               !alternatives.value.some(a => a.id === selectedId.value)) {
      selectedId.value = null
      selected.value = null
      if (sortedAlternatives.value.length) {
        selectAlternative(sortedAlternatives.value[0].id)
      }
    }
  } catch (err) {
    console.error('[alternatives list]', err)
  } finally {
    loadingList.value = false
  }
}

async function selectAlternative(id) {
  if (selectedId.value === id && selected.value) return
  selectedId.value = id
  selected.value = null
  loadingDetail.value = true
  viewingEmployeeId.value = null
  try {
    const detail = await apiGetAlternative(id)
    if (selectedId.value !== id) return
    selected.value = detail
    viewingEmployeeId.value = detail.scheduleData.employees[0]?.id ?? null
  } catch (err) {
    console.error('[alternative detail]', err)
  } finally {
    loadingDetail.value = false
  }
}

async function generate() {
  if (generating.value) return
  generating.value = true
  job.value = { status: 'queued', alternativeIds: [] }
  jobStartedAt.value = Date.now()
  jobElapsed.value = 0

  elapsedTimer = setInterval(() => {
    if (jobStartedAt.value) {
      jobElapsed.value = Math.floor((Date.now() - jobStartedAt.value) / 1000)
    }
  }, 500)

  try {
    const { jobId } = await apiGenerate(generateCount.value)
    pollJob(jobId)
  } catch (err) {
    console.error('[generate]', err)
    job.value = { status: 'error', error: err.message, alternativeIds: [] }
    stopGeneration()
  }
}

async function pollJob(jobId) {
  try {
    const status = await apiGetJob(jobId)
    job.value = status
    if (status.status === 'done') {
      stopGeneration()
      await loadAlternatives()
      if (status.alternativeIds?.length) {
        const newAlts = alternatives.value.filter(a =>
          status.alternativeIds.includes(a.id)
        )
        if (newAlts.length) {
          const best = newAlts.reduce((a, b) => (a.loss < b.loss ? a : b))
          selectAlternative(best.id)
        }
      }
    } else if (status.status === 'error') {
      stopGeneration()
    } else {
      pollTimer = setTimeout(() => pollJob(jobId), POLL_INTERVAL)
    }
  } catch (err) {
    console.error('[job poll]', err)
    job.value = { status: 'error', error: err.message, alternativeIds: [] }
    stopGeneration()
  }
}

function stopGeneration() {
  generating.value = false
  if (pollTimer) { clearTimeout(pollTimer); pollTimer = null }
  if (elapsedTimer) { clearInterval(elapsedTimer); elapsedTimer = null }
}

function dismissJob() {
  job.value = null
  jobStartedAt.value = null
  jobElapsed.value = 0
}

async function deleteAlternative(id) {
  const alt = alternatives.value.find(a => a.id === id)
  // if (!confirm(`Delete alternative #${id} (loss ${formatInt(alt?.loss)})?`)) return
  try {
    await apiDelete(id)
    alternatives.value = alternatives.value.filter(a => a.id !== id)
    if (selectedId.value === id) {
      selectedId.value = null
      selected.value = null
      if (sortedAlternatives.value.length) {
        selectAlternative(sortedAlternatives.value[0].id)
      }
    }
  } catch (err) {
    console.error('[delete]', err)
  }
}

/* ── lifecycle ───────────────────────────────────────── */
onMounted(loadAlternatives)

onBeforeUnmount(() => {
  if (pollTimer) clearTimeout(pollTimer)
  if (elapsedTimer) clearInterval(elapsedTimer)
})
</script>

<style scoped>
.alternatives-viewer {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 16px;
  background: #f8fafc;
  border-radius: 12px;
  font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif;
  color: #0f172a;
  height: 92vh;
  box-sizing: border-box;
  max-width: 1600px;
  margin: 0 auto;
}

/* toolbar */
.toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 4px 6px;
}
.toolbar-left { display: flex; align-items: baseline; gap: 10px; }
.toolbar-left h2 { margin: 0; font-size: 16px; font-weight: 700; }
.alt-count { font-size: 12px; color: #64748b; }
.toolbar-right { display: flex; align-items: center; gap: 10px; }
.inline-field {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 600;
  color: #475569;
}
.count-input {
  width: 52px;
  font: inherit;
  font-size: 13px;
  padding: 6px 8px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  text-align: right;
  font-variant-numeric: tabular-nums;
}
.count-input:focus { outline: 2px solid #93c5fd; border-color: #2563eb; }

.btn {
  font: inherit;
  font-size: 13px;
  font-weight: 600;
  padding: 8px 14px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  background: #fff;
  color: #334155;
  cursor: pointer;
}
.btn.primary { background: #2563eb; color: #fff; border-color: #2563eb; }
.btn.primary:hover:not(:disabled) { background: #1d4ed8; }
.btn:disabled { opacity: 0.5; cursor: not-allowed; }

/* job banner */
.job-banner {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 14px;
  border-radius: 8px;
  font-size: 13px;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  color: #1e40af;
}
.job-banner.running { background: #fef3c7; border-color: #fde68a; color: #92400e; }
.job-banner.done    { background: #dcfce7; border-color: #bbf7d0; color: #166534; }
.job-banner.error   { background: #fee2e2; border-color: #fecaca; color: #991b1b; }

.link {
  background: none;
  border: none;
  color: inherit;
  font: inherit;
  font-size: 12px;
  font-weight: 600;
  text-decoration: underline;
  cursor: pointer;
  padding: 0;
  margin-left: auto;
}
.spinner {
  display: inline-block;
  width: 12px;
  height: 12px;
  border-radius: 50%;
  border: 2px solid currentColor;
  border-top-color: transparent;
  animation: spin 0.8s linear infinite;
  vertical-align: middle;
  margin-right: 4px;
}
@keyframes spin { to { transform: rotate(360deg); } }

/* layout */
.layout {
  display: grid;
  grid-template-columns: 300px 1fr;
  gap: 12px;
  flex: 1;
  min-height: 0;
}

/* sidebar */
.sidebar {
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  min-height: 0;
}
.sidebar-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 14px;
  border-bottom: 1px solid #e2e8f0;
  font-size: 12px;
  font-weight: 700;
  color: #334155;
}
.alt-list {
  list-style: none;
  margin: 0;
  padding: 6px;
  overflow-y: auto;
  flex: 1;
  min-height: 0;
}
.alt-item {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 10px;
  padding-right: 30px;
  border-radius: 8px;
  cursor: pointer;
  border: 1px solid transparent;
  margin-bottom: 4px;
}
.alt-item:hover { background: #f8fafc; }
.alt-item.active {
  background: #eff6ff;
  border-color: #bfdbfe;
}
.alt-meta {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 6px;
}
.alt-title { font-size: 13px; font-weight: 600; }
.alt-loss {
  font-size: 11px;
  color: #475569;
  font-variant-numeric: tabular-nums;
}
.alt-stats {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}
.stat { padding: 1px 5px; border-radius: 4px; font-weight: 600; }
.stat.deficit { background: #fee2e2; color: #991b1b; }
.stat.under   { background: #fef3c7; color: #92400e; }
.stat.over    { background: #e0f2fe; color: #075985; }
.alt-time { font-size: 10.5px; color: #94a3b8; }

.delete {
  position: absolute;
  right: 8px;
  top: 8px;
  width: 20px;
  height: 20px;
  border: none;
  background: transparent;
  color: #94a3b8;
  font-size: 14px;
  border-radius: 4px;
  cursor: pointer;
}
.delete:hover { background: #fee2e2; color: #dc2626; }

.empty {
  padding: 24px 12px;
  font-size: 12px;
  color: #94a3b8;
  text-align: center;
  line-height: 1.6;
}

/* detail */
.detail {
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  min-height: 0;
}
.empty-detail {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 40px;
  color: #64748b;
  font-size: 13px;
}

/* metric cards */
.metrics {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(130px, 1fr));
  gap: 8px;
  padding: 12px 14px;
  border-bottom: 1px solid #e2e8f0;
  background: #fafbfc;
}
.metric { display: flex; flex-direction: column; gap: 2px; }
.metric-label {
  font-size: 10.5px;
  font-weight: 600;
  color: #64748b;
  text-transform: uppercase;
  letter-spacing: 0.03em;
}
.metric-value {
  font-size: 16px;
  font-weight: 700;
  color: #0f172a;
  font-variant-numeric: tabular-nums;
}
.metric-value.small { font-size: 12px; font-weight: 600; color: #475569; }

/* tabs */
.view-tabs {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 8px 14px;
  border-bottom: 1px solid #e2e8f0;
  flex-wrap: wrap;
}
.tab {
  font: inherit;
  font-size: 12px;
  font-weight: 600;
  padding: 6px 12px;
  border: 1px solid transparent;
  border-radius: 6px;
  background: transparent;
  color: #64748b;
  cursor: pointer;
}
.tab:hover { background: #f1f5f9; }
.tab.active {
  background: #eff6ff;
  color: #1d4ed8;
  border-color: #bfdbfe;
}
.tab-spacer { flex: 1; }

.legend {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  font-size: 11px;
  color: #475569;
}
.legend > span { display: inline-flex; align-items: center; gap: 4px; }
.legend.note { color: #94a3b8; font-style: italic; }
.swatch {
  display: inline-block;
  width: 11px;
  height: 11px;
  border-radius: 3px;
  border: 1px solid rgba(0, 0, 0, 0.05);
}
.swatch.deficit3 { background: #b91c1c; }
.swatch.deficit1 { background: #fca5a5; }
.swatch.met      { background: #86efac; }
.swatch.over     { background: #dbeafe; }
.swatch.shift    { background: #22c55e; }
.swatch.need     { background: #fef9c3; }

/* grid */
.scroller {
  flex: 1;
  overflow: auto;
  min-height: 0;
}
.grid {
  display: grid;
  grid-template-columns: 60px repeat(7, minmax(70px, 1fr));
  min-width: 640px;
  user-select: none;
  -webkit-user-select: none;
}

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
.day-name { font-size: 12px; font-weight: 700; }
.day-stat {
  font-size: 10px;
  color: #64748b;
  font-variant-numeric: tabular-nums;
}
.day-stat.deficit { color: #b91c1c; font-weight: 600; }
.day-stat.ok { color: #15803d; }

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

.cell {
  height: 16px;
  box-sizing: border-box;
  display: flex;
  align-items: center;
  justify-content: center;
  border-bottom: 1px solid #f1f5f9;
  border-left: 1px solid #f8fafc;
  background: #fff;
  font-size: 9.5px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  color: transparent;
}
.cell.deficit1 { background: #fecaca; color: #7f1d1d; }
.cell.deficit2 { background: #f87171; color: #fff; }
.cell.deficit3 { background: #b91c1c; color: #fff; }
.cell.met      { background: #86efac; }
.cell.over     { background: #dbeafe; }

/* per-employee cells */
.cell.shift { background: #22c55e; }
.cell.need  { background: #fef9c3; }
.cell.shift.need {
  background: #22c55e;
  box-shadow: inset 0 0 0 1px #ca8a04;
}

/* employee view */
.employee-view {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-height: 0;
}
.employee-selector {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  padding: 10px 14px;
  border-bottom: 1px solid #e2e8f0;
  background: #fafbfc;
}
.emp-chip {
  font: inherit;
  font-size: 12px;
  font-weight: 600;
  padding: 5px 10px;
  border: 1px solid #cbd5e1;
  border-radius: 999px;
  background: #fff;
  color: #334155;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.emp-chip:hover { background: #f1f5f9; }
.emp-chip.active {
  background: #1d4ed8;
  color: #fff;
  border-color: #1d4ed8;
}
.emp-hours {
  font-size: 10.5px;
  opacity: 0.85;
  font-variant-numeric: tabular-nums;
}

/* ── table view ──────────────────────────────────────── */
.table-scroller {
  flex: 1;
  overflow: auto;
  min-height: 0;
}

.shift-table {
  width: 100%;
  border-collapse: separate;
  border-spacing: 0;
  font-size: 12px;
  min-width: 820px;
}

.shift-table th,
.shift-table td {
  padding: 10px 12px;
  text-align: left;
  border-bottom: 1px solid #f1f5f9;
  vertical-align: top;
}

.shift-table thead th {
  position: sticky;
  top: 0;
  z-index: 2;
  background: #fff;
  font-weight: 700;
  color: #334155;
  font-size: 12px;
  border-bottom: 1px solid #cbd5e1;
}

.shift-table thead th.col-name { z-index: 3; }

.shift-table th.col-name,
.shift-table td.col-name {
  position: sticky;
  left: 0;
  z-index: 1;
  background: #fff;
  border-right: 1px solid #e2e8f0;
  font-weight: 600;
  min-width: 160px;
  max-width: 220px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.shift-table tbody tr:nth-child(even) td { background: #fafbfc; }
.shift-table tbody tr:nth-child(even) td.col-name { background: #f5f7fa; }

.shift-table tbody tr:hover td { background: #eef2ff; }
.shift-table tbody tr:hover td.col-name { background: #e0e7ff; }

.shift-table tfoot td {
  background: #f8fafc;
  border-top: 1px solid #cbd5e1;
  font-variant-numeric: tabular-nums;
  color: #334155;
}

.shift-table tfoot .required-row td {
  color: #64748b;
  font-size: 11.5px;
  background: #f8fafc;
}

.shift-table tfoot .foot-value { font-weight: 600; }

.shift-table .col-total {
  text-align: right;
  font-variant-numeric: tabular-nums;
  font-weight: 600;
  min-width: 80px;
}

.shift-time {
  display: block;
  font-size: 11.5px;
  font-weight: 600;
  color: #0f172a;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}

.shift-hours {
  display: block;
  margin-top: 1px;
  font-size: 10.5px;
  color: #64748b;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
}

.shift-cell-warn {
  color: #dc2626;
  font-size: 11px;
  margin-left: 2px;
  cursor: help;
}

.off {
  color: #94a3b8;
  font-style: italic;
  font-size: 11px;
}
</style>
