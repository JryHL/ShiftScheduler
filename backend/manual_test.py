import scheduler
import numpy as np

WEEKDAY_MATRIX = [0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,1,2,2,
     2,2,2,2,
     2,3,3,3,
     3,3,3,3,
     3,3,2,2,
     2,2,2,2,
     2,2,2,2,
     2,2,2,2,
     2,2,1,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0]

SATURDAY_MATRIX = [0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,1,2,2,
     2,2,2,2,
     2,3,3,3,
     3,3,3,3,
     3,3,2,2,
     2,2,2,2,
     2,2,2,2,
     2,2,1,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0]

SUNDAY_MATRIX = [0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0,
     0,0,0,0]

STAFFING_REQUIREMENT_MATRIX = np.array(([WEEKDAY_MATRIX] * 5) + [SATURDAY_MATRIX, SUNDAY_MATRIX])

FULL_AVAILABILITY = np.where(STAFFING_REQUIREMENT_MATRIX > 0, 1, 0)
BEGINNING_OF_WEEK_AVAILABILITY = FULL_AVAILABILITY.copy()
BEGINNING_OF_WEEK_AVAILABILITY[3:7] = 0
END_OF_WEEK_AVAILABILITY = FULL_AVAILABILITY.copy()
END_OF_WEEK_AVAILABILITY[0:3] = 0

# def test():
#     staff1_sched = np.where(STAFFING_REQUIREMENT_MATRIX > 0, 1, 0)
#     staff2_sched = np.where(STAFFING_REQUIREMENT_MATRIX > 1, 1, 0)
#     staff3_sched = np.where(STAFFING_REQUIREMENT_MATRIX > 2, 1, 0)
#     schedules = [staff1_sched, staff2_sched, staff3_sched]
#     target_hours = [35,30,15]
#     print(scheduler.get_fitness(STAFFING_REQUIREMENT_MATRIX, schedules, target_hours))

STAFF_TARGET_HRS = [30, 30, 15, 15]
STAFF_NAMES = ["Alice", "Bob", "Charlie", "David"]
AVAILABILITIES = [FULL_AVAILABILITY, FULL_AVAILABILITY, BEGINNING_OF_WEEK_AVAILABILITY, END_OF_WEEK_AVAILABILITY]

def test():
    staff_schedules = scheduler.create_optimized_schedule(STAFFING_REQUIREMENT_MATRIX, STAFF_TARGET_HRS, AVAILABILITIES)
    csv = scheduler.schedule_to_human_readable_csv(staff_schedules, STAFF_NAMES)
    print(csv)

if __name__ == "__main__":
    test()
