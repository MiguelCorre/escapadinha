import type { CalendarDay } from "./contract";

/** Match the exact return trip when opening a calendar from a filtered result.
 * The monthly anchor is still useful if scripts are disabled or the itinerary is gone. */
export function calendarPath(path: string, day: Pick<CalendarDay, "dep" | "ret">): string {
  return `${path}?ida=${day.dep}&volta=${day.ret}#mes-${day.dep.slice(0, 7)}`;
}
