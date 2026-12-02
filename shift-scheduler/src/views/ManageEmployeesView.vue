<template>
  <div class="employee-manager">
    <!-- ── sidebar ────────────────────────────────────────── -->
    <aside class="sidebar">
      <div class="sidebar-header">
        <h2>Employees</h2>
        <div class="header-actions">
          <span class="save-status" :class="saveState">
            <span class="dot"></span>{{ saveLabel }}
          </span>
          <button class="add" type="button" :disabled="loading || adding" @click="addEmployee">
            {{ adding ? '…' : '+ Add' }}
          </button>
        </div>
      </div>

      <ul class="employee-list">
        <li
          v-for="emp in employees"
          :key="emp.id"
          class="employee-item"
          :class="{ active: emp.id === selectedId }"
          @click="selectedId = emp.id"
        >
          <div class="emp-meta">
            <span class="emp-name">{{ emp.name || 'Unnamed employee' }}</span>
            <span class="emp-hours" :class="hoursClass(emp)">
              {{ formatHours(employeeHours(emp)) }} / {{ formatHours(emp.targetHours) }} h
            </span>
          </div>
          <button
            type="button"
            class="delete"
            title="Delete employee"
            @click.stop="deleteEmployee(emp.id)"
          >×</button>
        </li>

        <li v-if="loading && employees.length === 0" class="empty">Loading employees…</li>
        <li v-else-if="employees.length === 0" class="empty">
          No employees yet.<br />Click “+ Add” to create one.
        </li>
      </ul>
    </aside>

    <!-- ── editor ─────────────────────────────────────────── -->
    <main class="editor" v-if="selected">
      <div class="editor-header">
        <input
          v-model="selected.name"
          type="text"
          class="name-input"
          placeholder="Employee name"
        />
        <label class="field">
          <span>Target hours / week</span>
          <input
            v-model.number="selected.targetHours"
            type="number"
            min="0"
            max="168"
            step="0.25"
            class="hours-input"
          />
        </label>
      </div>

      <div class="grid-toolbar">
        <div class="legend">
          <span><span class="swatch available"></span>Available</span>
          <span><span class="swatch unavailable"></span>Unavailable</span>
        </div>
        <div class="hint">Left-drag to mark available · Right-drag to erase</div>
        <div class="summary">
          <strong>{{ formatHours(employeeHours(selected)) }} h</strong> marked
          <span v-if="targetPct !== null" class="pct" :class="{ met: targetPct >= 100 }">
            · {{ targetPct }}% of target
          </span>
        </div>
      </div>

      <div class="scroller">
        <div class="grid" @pointerdown="onPointerDown" @contextmenu.prevent>
          <div class="corner"></div>
          <div v-for="day in DAYS" :key="day" class="day-header">{{ day }}</div>

          <template v-for="slot in SLOTS" :key="slot">
            <div class="time-label" :class="{ hour: (slot - 1) % 4 === 0 }">
              {{ (slot - 1) % 4 === 0 ? slotLabel(slot - 1) : '' }}
            </div>
            <div
              v-for="di in DAYS.length"
              :key="di"
              class="cell"
              :class="{
                available: selected.availability[di - 1][slot - 1],
                'hour-end': slot % 4 === 0,
                weekend: di > 5
              }"
              :data-day="di - 1"
              :data-slot="slot - 1"
            ></div>
          </template>
        </div>
      </div>

      <div class="editor-footer">
        <button
          type="button"
          class="btn"
          :disabled="employeeHours(selected) === 0"
          @click="clearAvailability(selected)"
        >Clear availability</button>
      </div>
    </main>

    <main class="editor empty-editor" v-else>
      <p v-if="loading">Loading…</p>
      <p v-else>Select an employee from the list, or click <strong>+ Add</strong> to create one.</p>
    </main>
  </div>
</template>

<script setup>
import { ref, reactive, computed, watch, onMounted, onBeforeUnmount } from 'vue'

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
const SLOTS = 96
const SLOT_HOURS = 0.25

const API_EMPLOYEES = 'http://127.0.0.1:8000/api/employees'

/** employees: { id, name, targetHours, availability[7][96] } */
const employees = reactive([])
const selectedId = ref(null)
const loading = ref(true)
const adding = ref(false)
const saveState = ref('idle') // 'idle' | 'saving' | 'saved' | 'error'

let hydrating = false         // true while applying server payloads
let saveTimer = null
let pendingSave = null        // { id, payload } captured at schedule time

const selected = computed(
  () => employees.find(e => e.id === selectedId.value) ?? null
)

/* ── API helpers ─────────────────────────────────────── */
async function apiLoadEmployees() {
  const res = await fetch(API_EMPLOYEES)
  if (!res.ok) throw new Error(`GET ${API_EMPLOYEES} → ${res.status}`)
  return res.json()
}

async function apiCreateEmployee(body) {
  const res = await fetch(API_EMPLOYEES, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body)
  })
  if (!res.ok) throw new Error(`POST ${API_EMPLOYEES} → ${res.status}`)
  return res.json()
}

async function apiUpdateEmployee(id, body) {
  const res = await fetch(`${API_EMPLOYEES}/${id}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body)
  })
  if (!res.ok) throw new Error(`PUT ${API_EMPLOYEES}/${id} → ${res.status}`)
  return res.json()
}

async function apiDeleteEmployee(id) {
  const res = await fetch(`${API_EMPLOYEES}/${id}`, { method: 'DELETE' })
  if (!res.ok && res.status !== 404) {
    throw new Error(`DELETE ${API_EMPLOYEES}/${id} → ${res.status}`)
  }
}

/* ── shape helpers ───────────────────────────────────── */
function makeAvailability() {
  return Array.from({ length: DAYS.length }, () => new Array(SLOTS).fill(false))
}

function normalizeEmployee(raw) {
  return {
    id: raw.id,
    name: raw.name ?? '',
    targetHours: Number(raw.targetHours ?? raw.target_hours ?? 40) || 0,
    availability: raw.availability ?? makeAvailability()
  }
}

function formatHours(h) {
  const n = Number(h) || 0
  return Number.isInteger(n) ? String(n) : n.toFixed(2).replace(/0+$/, '')
}

function employeeHours(emp) {
  let count = 0
  for (const day of emp.availability) {
    for (const v of day) if (v) count++
  }
  return count * SLOT_HOURS
}

function hoursClass(emp) {
  const have = employeeHours(emp)
  const target = Number(emp.targetHours) || 0
  if (target === 0) return ''
  return have >= target ? 'met' : 'under'
}

const targetPct = computed(() => {
  if (!selected.value) return null
  const target = Number(selected.value.targetHours) || 0
  if (target <= 0) return null
  return Math.round((employeeHours(selected.value) / target) * 100)
})

const saveLabel = computed(() => {
  if (loading.value) return 'Loading…'
  switch (saveState.value) {
    case 'saving': return 'Saving…'
    case 'saved': return 'Saved'
    case 'error': return 'Save failed'
    default: return 'Ready'
  }
})

function slotLabel(index) {
  const h = Math.floor(index / 4)
  const m = (index % 4) * 15
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`
}

/* ── load / save orchestration ───────────────────────── */
async function loadEmployees() {
  loading.value = true
  saveState.value = 'idle'
  hydrating = true
  try {
    const { employees: list } = await apiLoadEmployees()
    employees.splice(0, employees.length, ...list.map(normalizeEmployee))
    selectedId.value = employees[0]?.id ?? null
  } catch (err) {
    console.error('[employees load]', err)
    saveState.value = 'error'
  } finally {
    // let the deep watcher flush while hydrating is still true
    await Promise.resolve()
    hydrating = false
    loading.value = false
  }
}

function scheduleSave() {
  if (hydrating) return
  const s = selected.value
  if (!s) return

  pendingSave = {
    id: s.id,
    payload: {
      name: s.name,
      targetHours: Number(s.targetHours) || 0,
      availability: s.availability.map(d => [...d])
    }
  }
  saveState.value = 'saving'
  if (saveTimer) clearTimeout(saveTimer)
  saveTimer = setTimeout(flushSave, 600)
}

async function flushSave() {
  if (saveTimer) {
    clearTimeout(saveTimer)
    saveTimer = null
  }
  if (!pendingSave) return
  const { id, payload } = pendingSave
  pendingSave = null
  try {
    await apiUpdateEmployee(id, payload)
    saveState.value = 'saved'
  } catch (err) {
    console.error('[employee save]', err)
    saveState.value = 'error'
  }
}

/* Flush a pending save for the *outgoing* selection before switching away. */
watch(selectedId, (newId, oldId) => {
  if (hydrating) return
  if (oldId != null && pendingSave && pendingSave.id === oldId) {
    flushSave()
  }
})

/* Autosave on any content change of the currently-selected employee.
   Skip when the *identity* changes (that's just a selection switch). */
watch(
  () => {
    const s = selected.value
    if (!s) return null
    return {
      id: s.id,
      name: s.name,
      targetHours: Number(s.targetHours) || 0,
      availability: s.availability
    }
  },
  (val, oldVal) => {
    if (hydrating || !val) return
    if (oldVal && oldVal.id !== val.id) return // selection change, not edit
    scheduleSave()
  },
  { deep: true }
)

/* ── CRUD ────────────────────────────────────────────── */
async function addEmployee() {
  if (adding.value) return
  adding.value = true
  try {
    const created = await apiCreateEmployee({
      name: `Employee ${employees.length + 1}`,
      targetHours: 40,
      availability: makeAvailability()
    })
    hydrating = true
    employees.push(normalizeEmployee(created))
    selectedId.value = created.id
    await Promise.resolve()
    hydrating = false
  } catch (err) {
    console.error('[employee add]', err)
    saveState.value = 'error'
  } finally {
    adding.value = false
  }
}

async function deleteEmployee(id) {
  const idx = employees.findIndex(e => e.id === id)
  if (idx === -1) return
  const emp = employees[idx]

  if (employeeHours(emp) > 0 &&
      !confirm(`Delete “${emp.name || 'this employee'}”? Their availability will be lost.`)) {
    return
  }

  // cancel any pending save for this employee before it 404s
  if (pendingSave?.id === id) {
    if (saveTimer) { clearTimeout(saveTimer); saveTimer = null }
    pendingSave = null
  }

  try {
    await apiDeleteEmployee(id)
  } catch (err) {
    console.error('[employee delete]', err)
    saveState.value = 'error'
    return
  }

  hydrating = true
  employees.splice(idx, 1)
  if (selectedId.value === id) selectedId.value = employees[0]?.id ?? null
  await Promise.resolve()
  hydrating = false
}

function clearAvailability(emp) {
  for (const day of emp.availability) day.fill(false)
}

/* ── drag logic (bounding box) ───────────────────────── */
let dragActive = false
let anchor = null
let paintValue = true
let snapshot = null
let prevBox = null
let dragEmp = null

function cellFromEvent(e) {
  const el = e.target?.closest?.('[data-day]')
  return el ? { day: Number(el.dataset.day), slot: Number(el.dataset.slot) } : null
}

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
  const emp = dragEmp
  if (!emp) return
  if (prevBox) {
    for (let d = prevBox.minDay; d <= prevBox.maxDay; d++) {
      for (let s = prevBox.minSlot; s <= prevBox.maxSlot; s++) {
        if (!inBox(newBox, d, s)) emp.availability[d][s] = snapshot[d][s]
      }
    }
  }
  for (let d = newBox.minDay; d <= newBox.maxDay; d++) {
    for (let s = newBox.minSlot; s <= newBox.maxSlot; s++) {
      emp.availability[d][s] = paintValue
    }
  }
  prevBox = newBox
}

function onPointerDown(e) {
  if (loading.value) return
  if (e.button !== 0 && e.button !== 2) return
  const cell = cellFromEvent(e)
  const emp = selected.value
  if (!cell || !emp) return

  e.preventDefault()
  dragActive = true
  paintValue = e.button === 0 // left = mark available, right = erase
  anchor = cell
  dragEmp = emp
  snapshot = emp.availability.map(day => [...day])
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
  dragEmp = null
  window.removeEventListener('pointermove', onPointerMove)
  window.removeEventListener('pointerup', onPointerUp)
  window.removeEventListener('pointercancel', onPointerUp)
}

/* ── lifecycle ───────────────────────────────────────── */
onMounted(loadEmployees)

onBeforeUnmount(() => {
  // cancel timer, best-effort flush on unmount
  if (saveTimer) { clearTimeout(saveTimer); saveTimer = null }
  if (pendingSave) flushSave()
  window.removeEventListener('pointermove', onPointerMove)
  window.removeEventListener('pointerup', onPointerUp)
  window.removeEventListener('pointercancel', onPointerUp)
})
</script>

<style scoped>
.employee-manager {
  display: grid;
  grid-template-columns: 280px 1fr;
  gap: 16px;
  padding: 16px;
  background: #f8fafc;
  border-radius: 12px;
  font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif;
  color: #0f172a;
  max-width: 1400px;
  margin: 0 auto;
  height: 90vh;
  box-sizing: border-box;
}

/* ── sidebar ──────────────────────────────────────────── */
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
  gap: 8px;
  padding: 12px 14px;
  border-bottom: 1px solid #e2e8f0;
  flex-wrap: wrap;
}
.sidebar-header h2 {
  margin: 0;
  font-size: 14px;
  font-weight: 700;
  color: #334155;
}
.header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.add {
  font: inherit;
  font-size: 12px;
  font-weight: 700;
  padding: 5px 10px;
  background: #2563eb;
  color: #fff;
  border: none;
  border-radius: 6px;
  cursor: pointer;
}
.add:hover:not(:disabled) { background: #1d4ed8; }
.add:disabled { opacity: 0.6; cursor: not-allowed; }

/* save status pill */
.save-status {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 11px;
  font-weight: 600;
  color: #475569;
  padding: 3px 8px 3px 6px;
  border-radius: 999px;
  background: #f1f5f9;
  border: 1px solid #e2e8f0;
}
.save-status .dot {
  width: 6px;
  height: 6px;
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

.employee-list {
  list-style: none;
  margin: 0;
  padding: 6px;
  overflow-y: auto;
  flex: 1;
  min-height: 0;
}
.employee-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px;
  border-radius: 8px;
  cursor: pointer;
  transition: background 0.1s;
}
.employee-item:hover { background: #f1f5f9; }
.employee-item.active {
  background: #eff6ff;
  box-shadow: inset 0 0 0 1px #bfdbfe;
}

.emp-meta {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.emp-name {
  font-size: 13px;
  font-weight: 600;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.emp-hours {
  font-size: 11px;
  color: #64748b;
  font-variant-numeric: tabular-nums;
}
.emp-hours.under { color: #c2410c; }
.emp-hours.met { color: #15803d; font-weight: 600; }

.delete {
  flex: none;
  width: 22px;
  height: 22px;
  display: grid;
  place-items: center;
  border: none;
  background: transparent;
  color: #94a3b8;
  font-size: 16px;
  line-height: 1;
  border-radius: 4px;
  cursor: pointer;
}
.delete:hover { background: #fee2e2; color: #dc2626; }

.empty {
  padding: 20px 12px;
  font-size: 12px;
  color: #94a3b8;
  text-align: center;
  line-height: 1.6;
}

/* ── editor ───────────────────────────────────────────── */
.editor {
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  min-height: 0;
}
.empty-editor {
  align-items: center;
  justify-content: center;
  padding: 40px;
  color: #64748b;
  font-size: 13px;
  text-align: center;
}

.editor-header {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 12px 14px;
  border-bottom: 1px solid #e2e8f0;
  flex-wrap: wrap;
}
.name-input {
  flex: 1;
  min-width: 180px;
  font: inherit;
  font-size: 14px;
  font-weight: 600;
  padding: 7px 10px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  color: #0f172a;
}
.name-input:focus,
.hours-input:focus {
  outline: 2px solid #93c5fd;
  outline-offset: 0;
  border-color: #2563eb;
}

.field {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: #475569;
  font-weight: 600;
}
.hours-input {
  width: 70px;
  font: inherit;
  font-size: 13px;
  padding: 6px 8px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  font-variant-numeric: tabular-nums;
  text-align: right;
}

.grid-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 14px;
  border-bottom: 1px solid #e2e8f0;
  background: #fafbfc;
  font-size: 12px;
}
.legend {
  display: flex;
  align-items: center;
  gap: 12px;
  color: #475569;
}
.legend > span { display: inline-flex; align-items: center; gap: 5px; }
.swatch {
  display: inline-block;
  width: 12px;
  height: 12px;
  border-radius: 3px;
}
.swatch.available { background: #22c55e; }
.swatch.unavailable { background: #fff; border: 1px solid #cbd5e1; }
.hint { color: #64748b; font-size: 11px; }
.summary { color: #334155; font-variant-numeric: tabular-nums; }
.summary .pct { color: #c2410c; }
.summary .pct.met { color: #15803d; font-weight: 600; }

.scroller {
  flex: 1;
  overflow: auto;
  min-height: 0;
}

/* ── grid ─────────────────────────────────────────────── */
.grid {
  display: grid;
  grid-template-columns: 60px repeat(7, minmax(70px, 1fr));
  min-width: 640px;
  cursor: crosshair;
  user-select: none;
  -webkit-user-select: none;
  touch-action: none;
  --paint-preview: rgba(34, 197, 94, 0.35);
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
  align-items: center;
  justify-content: center;
  padding: 8px 4px;
  border-left: 1px solid #f1f5f9;
  font-size: 13px;
  font-weight: 700;
  color: #334155;
}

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
  border-bottom: 1px solid #f1f5f9;
  border-left: 1px solid #f8fafc;
  background: #fff;
}
.cell.weekend { background: #fcfdff; }
.cell.hour-end { border-bottom-color: #e2e8f0; }
.cell.available {
  background: #22c55e;
  border-bottom-color: #16a34a;
  border-left-color: #16a34a;
}
.cell.available.weekend { background: #22c55e; }
.cell:not(.available):hover { background: var(--paint-preview); }

.editor-footer {
  padding: 10px 14px;
  border-top: 1px solid #e2e8f0;
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  background: #fafbfc;
}
.btn {
  font: inherit;
  font-size: 12px;
  font-weight: 600;
  padding: 7px 12px;
  border-radius: 6px;
  border: 1px solid #cbd5e1;
  background: #fff;
  color: #334155;
  cursor: pointer;
}
.btn:hover:not(:disabled) { background: #f1f5f9; }
.btn:disabled { opacity: 0.5; cursor: not-allowed; }
</style>
