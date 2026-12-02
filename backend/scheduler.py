import numpy as np
import random
import copy
import math

INSUFFICIENT_STAFFING_PENALTY = 70
STAFF_INSUFFICIENT_HRS_PENALTY = 5
STAFF_OVER_HRS_PENALTY = 20
EXCESS_STAFFING_PENALTY = 15
INITIAL_TEMP = 2500
COOLING_ALPHA = 0.99
TEMP_CUTOFF = 3
E_CONST = 2.71828
"""
staffing_requirements: numpy array for staff members required per quarter hour in a given week; week starts monday
staff_schedules: regular list of numpy arrays identical format to staffing_requirements; 1 if the staff member in question is scheduled to work at that time, 0 otherwise
staff_target_hours: the target number of hours of each staff member, in the same order as staff_schedules
"""
def get_loss(staffing_requirements, staff_schedules, staff_target_hours):


    deviation = np.copy(staffing_requirements)
    staff_hours = []
    for schedule in staff_schedules:
        deviation -= schedule
        staff_hours.append((schedule > 0).sum() / 4)

    # number of quarter hours where staffing requirements are not met
    staffing_insufficiencies = (deviation > 0).sum()

    excess_staffing = (-deviation > 0).sum()

    staff_hours_np = np.array(staff_hours)
    staff_target_hours_np = np.array(staff_target_hours)

    # amount of hours that individual staff members are over or under their target by
    hour_differences = staff_hours_np - staff_target_hours_np
    individual_staff_overages = np.sum(hour_differences[hour_differences > 0])
    individual_staff_insufficient_hrs = -np.sum(hour_differences[hour_differences < 0])



    loss = (INSUFFICIENT_STAFFING_PENALTY * staffing_insufficiencies) + (STAFF_INSUFFICIENT_HRS_PENALTY * individual_staff_insufficient_hrs) + (STAFF_OVER_HRS_PENALTY * individual_staff_overages) + (EXCESS_STAFFING_PENALTY * excess_staffing)
    return loss, staffing_insufficiencies, individual_staff_insufficient_hrs, individual_staff_overages, excess_staffing

"""
Randomly changes a single day in a single schedule while preserving contiguousness and not adding hours where it is categorically not needed
"""
def randomly_change_day(staff_schedules, staffing_requirements, availabilities):
    schedules_copy = copy.deepcopy(staff_schedules)
    selected_employee = random.randrange(0, len(schedules_copy))
    day_of_week = random.randint(0,6)
    required_day = staffing_requirements[day_of_week]

    # Create new day with random start and end times
    new_start_idx = random.randint(0,95)
    new_end_idx = random.randint(new_start_idx, 95)
    new_day = np.zeros_like(schedules_copy[selected_employee][day_of_week])
    new_day[new_start_idx:new_end_idx+1] = 1
    # Use AND mask to ensure that new day does not have extra time where it is clearly not needed
    new_day[required_day == 0] = 0

    # Use mask to ensure new day does not conflict with staff availabilities
    new_day[availabilities[selected_employee][day_of_week] == 0] = 0
    schedules_copy[selected_employee][day_of_week] = new_day

    return schedules_copy

def _largest_contiguous_run(mask):
    """Return (start, end) of the longest True run in `mask`, or None if empty."""
    if not mask.any():
        return None
    best = (-1, -1)
    run_start = -1
    for i, v in enumerate(mask):
        if v:
            if run_start == -1:
                run_start = i
            if i - run_start > best[1] - best[0]:
                best = (run_start, i)
        else:
            run_start = -1
    return best


def _apply_local_move(current_day, required_day, avail_day, move):
    n = len(current_day)
    has_shift = bool(current_day.any())

    if move == 'replace' or not has_shift:
        start = random.randint(0, n - 1)
        end = random.randint(start, n - 1)
        window = np.zeros_like(current_day)
        window[start:end + 1] = 1
    elif move == 'grow':
        window = current_day.copy()
        first, last = np.where(window == 1)[0][[0, -1]]
        if random.random() < 0.5:
            new_first = max(0, first - random.randint(1, 4))
            window[new_first:first] = 1
        else:
            new_last = min(n - 1, last + random.randint(1, 4))
            window[last + 1:new_last + 1] = 1
    elif move == 'shrink':
        window = current_day.copy()
        first, last = np.where(window == 1)[0][[0, -1]]
        length = last - first + 1
        if length <= 1:
            return current_day
        amount = min(length - 1, random.randint(1, 4))
        if random.random() < 0.5:
            window[first:first + amount] = 0
        else:
            window[last - amount + 1:last + 1] = 0
    elif move == 'shift':
        window = current_day.copy()
        first, last = np.where(window == 1)[0][[0, -1]]
        length = last - first + 1
        delta = random.randint(-4, 4)
        if delta == 0:
            return current_day
        new_first = max(0, min(n - length, first + delta))
        window[:] = 0
        window[new_first:new_first + length] = 1
    else:
        return current_day

    window[required_day == 0] = 0
    window[avail_day == 0] = 0

    # Re-impose contiguity: keep only the longest surviving run
    bounds = _largest_contiguous_run(window.astype(bool))
    if bounds is None:
        return np.zeros_like(window)
    start, end = bounds
    contiguous = np.zeros_like(window)
    contiguous[start:end + 1] = 1
    return contiguous


# def randomly_change_day(staff_schedules, staffing_requirements, availabilities):
#     schedules_copy = copy.deepcopy(staff_schedules)
#     n = len(schedules_copy)
#
#     # Bias employee selection toward those furthest from target
#     staff_hours = np.array([(s > 0).sum() / 4 for s in staff_schedules])
#     targets = np.array([(s > 0).sum() / 4 for s in staff_schedules])  # placeholder
#     selected_employee = random.randrange(0, n)
#     day_of_week = random.randint(0, 6)
#
#     required_day = staffing_requirements[day_of_week]
#     avail_day = availabilities[selected_employee][day_of_week]
#     current_day = schedules_copy[selected_employee][day_of_week]
#
#     move = random.choices(
#         ['grow', 'shrink', 'shift', 'replace'],
#         weights=[3, 3, 2, 2],
#     )[0]
#     schedules_copy[selected_employee][day_of_week] = _apply_local_move(
#         current_day, required_day, avail_day, move
#     )
#     return schedules_copy

def trim_excess_hours(staff_schedules, staffing_requirements, staff_target_hours):
    """Greedy edge trimming. Removes a slot only when total loss strictly improves."""
    schedules = [s.copy() for s in staff_schedules]
    current_loss = get_loss(staffing_requirements, schedules, staff_target_hours)[0]
    improved = True
    passes = 0
    while improved and passes < 10:
        improved = False
        passes += 1
        for emp_idx in range(len(schedules)):
            for day_idx in range(7):
                day = schedules[emp_idx][day_idx]
                # Trim from edges until no more single-slot removals improve
                while day.any():
                    positions = np.where(day == 1)[0]
                    removed = False
                    for edge in (positions[0], positions[-1]):
                        day[edge] = 0
                        new_loss = get_loss(
                            staffing_requirements, schedules, staff_target_hours
                        )[0]
                        if new_loss < current_loss:
                            current_loss = new_loss
                            improved = removed = True
                            break
                        day[edge] = 1       # revert
                    if not removed:
                        break
    return schedules

def create_optimized_schedule(staffing_requirements, staff_target_hours, availabilities):
    staff_schedules = []
    # Initialize with reasonable defaults (present whenever there is some kind of need)
    for i in range(0, len(staff_target_hours)):
        staff_schedules.append(np.where(staffing_requirements > 0, 1, 0))

    for idx, sched in enumerate(staff_schedules):
        sched[availabilities[idx] == 0] = 0

    temp = INITIAL_TEMP
    last_loss = get_loss(staffing_requirements, staff_schedules, staff_target_hours)[0]
    print(f"Loss: {last_loss}")
    while temp > TEMP_CUTOFF:
        modified_sched = randomly_change_day(staff_schedules, staffing_requirements, availabilities)
        new_loss = get_loss(staffing_requirements, modified_sched, staff_target_hours)[0]

        change = new_loss - last_loss
        if change <= 0:
            staff_schedules = modified_sched
            last_loss = new_loss
            print(f"Loss: {last_loss}")
        else:
            if random.random() < math.pow(E_CONST, (-change)/temp):
                staff_schedules = modified_sched
                last_loss = new_loss
                print(f"Loss: {last_loss}, loss increase accepted due to simulated annealing")

        temp *= COOLING_ALPHA


    staff_schedules = trim_excess_hours(
        staff_schedules, staffing_requirements, staff_target_hours
    )
    loss_metrics = get_loss(staffing_requirements, staff_schedules, staff_target_hours)
    print(f"Insufficiencies {loss_metrics[1]}, "
          f"under {loss_metrics[2]}, over {loss_metrics[3]}, "
          f"excess slots {loss_metrics[4]}")
    return staff_schedules

def index_to_time(quarter_hr_idx, is_end_time):
    idx = quarter_hr_idx
    if is_end_time:
        idx += 1
    hour_component = idx // 4
    minute_component = (idx % 4) * 15
    return f"{hour_component}:{minute_component}"

def schedule_to_human_readable_csv(staff_schedules, names):
    csv_builder = []
    week_dates = ["Name", "Mon", "Tues", "Wed", "Thurs", "Fri", "Sat", "Sun"]
    csv_builder.append(",".join(week_dates))
    for idx, schedule in enumerate(staff_schedules):
        row_builder = []
        row_builder.append(names[idx])
        for day in schedule:
            if not np.any(day == 1):
                row_builder.append("OFF")
            else:
                begin_idx = np.where(day == 1)[0][0]
                end_idx = np.where(day == 1)[0][-1]
                row_builder.append(f"{index_to_time(begin_idx, False)} - {index_to_time(end_idx, True)}")
        csv_builder.append(",".join(row_builder))
    csv_text = "\n".join(csv_builder)
    with open("./schedule.csv", "w") as f:
        f.write(csv_text)
