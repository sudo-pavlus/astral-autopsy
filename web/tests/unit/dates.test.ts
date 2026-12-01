import { describe, expect, it } from "vitest";
import {
  addDays,
  clampDay,
  dayFromNumber,
  dayIndex,
  dayNumber,
  daysInMonth,
  isDay,
  isLeapYear,
  parseDay,
  todayUtc,
  yearOf,
} from "../../src/data/dates";

const FIRST = "2020-01-01";
const LAST = "2027-12-31";

describe("parseDay / isDay", () => {
  it("accepts zero-padded real calendar days", () => {
    expect(parseDay("2026-12-03")).toEqual({ y: 2026, m: 12, d: 3 });
    expect(isDay("2020-02-29")).toBe(true);
    expect(isDay("2024-02-29")).toBe(true);
    expect(isDay("2027-12-31")).toBe(true);
  });

  it("rejects malformed and impossible days", () => {
    for (const s of ["2021-02-29", "2023-02-29", "2026-13-01", "2026-00-10", "2026-04-31", "2026-1-01", "26-01-01", "2026-01-01T00:00:00Z", "", " 2026-01-01", "0999-01-01"]) {
      expect(isDay(s), s).toBe(false);
    }
    expect(isDay(20260101)).toBe(false);
  });

  it("knows the Gregorian leap years", () => {
    expect([2020, 2024, 2028, 2000].map(isLeapYear)).toEqual([true, true, true, true]);
    expect([2021, 2022, 2023, 2025, 2026, 2027, 1900, 2100].map(isLeapYear)).toEqual(Array(8).fill(false));
    expect(daysInMonth(2020, 2)).toBe(29);
    expect(daysInMonth(2026, 2)).toBe(28);
  });
});

describe("day arithmetic is exact and time-zone free", () => {
  it("dayNumber and dayFromNumber round-trip every day of the covered range", () => {
    const n0 = dayNumber(FIRST);
    const n1 = dayNumber(LAST);
    expect(n1 - n0 + 1).toBe(366 + 365 + 365 + 365 + 366 + 365 + 365 + 365); // 2920 days
    for (let n = n0; n <= n1; n++) {
      const d = dayFromNumber(n);
      expect(dayNumber(d)).toBe(n);
    }
  });

  it("indexes daily arrays across leap years", () => {
    expect(dayIndex("2020-01-01", "2020-01-01")).toBe(0);
    expect(dayIndex("2020-02-29", "2020-01-01")).toBe(59);
    expect(dayIndex("2020-03-01", "2020-01-01")).toBe(60);
    expect(dayIndex("2020-12-31", "2020-01-01")).toBe(365); // 366-day year: last index 365
    expect(dayIndex("2021-12-31", "2021-01-01")).toBe(364);
    expect(dayIndex("2023-12-31", "2020-01-01")).toBe(1460); // dev period has 1461 days
    expect(dayIndex("2024-02-29", "2024-01-01")).toBe(59);
    expect(dayIndex("2024-12-31", "2024-01-01")).toBe(365);
    expect(dayIndex("2026-10-31", "2024-01-01")).toBe(1034); // test period has 1035 days
    expect(dayIndex("2027-12-31", "2027-01-01")).toBe(364);
    expect(dayIndex("2019-12-31", "2020-01-01")).toBe(-1);
  });

  it("adds days across month, year and leap boundaries", () => {
    expect(addDays("2020-02-28", 1)).toBe("2020-02-29");
    expect(addDays("2020-02-29", 1)).toBe("2020-03-01");
    expect(addDays("2021-02-28", 1)).toBe("2021-03-01");
    expect(addDays("2023-12-31", 1)).toBe("2024-01-01");
    expect(addDays("2027-12-31", 1)).toBe("2028-01-01");
    expect(addDays("2020-01-01", 1460)).toBe("2023-12-31");
    expect(addDays("2020-01-01", -1)).toBe("2019-12-31");
  });

  it("takes the visitor's UTC day, not the local day", () => {
    // 20:00 in UTC-8 on 2 Dec is already 3 Dec in UTC; 10:00 in UTC+13 on 3 Dec is still 2 Dec in UTC.
    expect(todayUtc(new Date("2026-12-03T04:00:00Z"))).toBe("2026-12-03");
    expect(todayUtc(new Date("2026-12-02T21:00:00Z"))).toBe("2026-12-02");
    expect(todayUtc(new Date("2026-12-02T23:59:59.999Z"))).toBe("2026-12-02");
    expect(todayUtc(new Date("2026-12-03T00:00:00Z"))).toBe("2026-12-03");
    expect(todayUtc(new Date("2028-02-29T12:00:00Z"))).toBe("2028-02-29");
  });

  it("throws on invalid input instead of guessing", () => {
    expect(() => dayNumber("2026-02-30")).toThrow(RangeError);
    expect(() => dayFromNumber(1.5)).toThrow(RangeError);
    expect(() => yearOf("nope")).toThrow(RangeError);
  });
});

describe("clampDay (Req 6.6)", () => {
  it("keeps covered days, including both ends", () => {
    expect(clampDay("2026-12-03", FIRST, LAST)).toEqual({ day: "2026-12-03", requested: "2026-12-03", clamped: null });
    expect(clampDay(FIRST, FIRST, LAST).clamped).toBeNull();
    expect(clampDay(LAST, FIRST, LAST)).toEqual({ day: LAST, requested: LAST, clamped: null });
    expect(clampDay("2024-02-29", FIRST, LAST).clamped).toBeNull();
  });

  it("clamps before the range to the first day", () => {
    expect(clampDay("2019-12-31", FIRST, LAST)).toEqual({ day: FIRST, requested: "2019-12-31", clamped: "before" });
    expect(clampDay("1999-06-15", FIRST, LAST)).toEqual({ day: FIRST, requested: "1999-06-15", clamped: "before" });
  });

  it("clamps after the range to the last day (2027-12-31)", () => {
    expect(clampDay("2028-01-01", FIRST, LAST)).toEqual({ day: LAST, requested: "2028-01-01", clamped: "after" });
    expect(clampDay("2031-05-02", FIRST, LAST)).toEqual({ day: LAST, requested: "2031-05-02", clamped: "after" });
    expect(clampDay("9999-12-31", FIRST, LAST).day).toBe(LAST);
  });

  it("string comparison agrees with day-number comparison for every covered day and neighbours", () => {
    const n0 = dayNumber(FIRST) - 3;
    const n1 = dayNumber(LAST) + 3;
    for (let n = n0; n <= n1; n++) {
      const d = dayFromNumber(n);
      const c = clampDay(d, FIRST, LAST);
      const expected = n < dayNumber(FIRST) ? FIRST : n > dayNumber(LAST) ? LAST : d;
      expect(c.day).toBe(expected);
    }
  });

  it("rejects bad days and empty ranges", () => {
    expect(() => clampDay("2026-02-30", FIRST, LAST)).toThrow(RangeError);
    expect(() => clampDay("2026-01-01", LAST, FIRST)).toThrow(RangeError);
  });
});
