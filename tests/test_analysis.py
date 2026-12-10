from unittest import TestCase

import numpy as np
import pandas as pd

from mos.data import (
    END,
    MONTHS,
    MONTH_KEY,
    REFERENCE,
    START,
    WINTER,
    annual_totals,
    altitude_band,
    comparison_rows,
    coverage_sample,
    covered_months,
    crosscheck_astat,
    load_tourism,
    read_csv,
    regular_panel,
    season_totals,
)
from mos.extension import HOTEL_COUNTRIES, hotel_comparison
from mos.statistics import gini, load_official
from mos.weather import join_weather
from mos.weather_source import DAYS, HOURS, archive_files, summarize_daily


def tourism_rows(dates, counts, country="IT", muni_id="021001"):
    return pd.DataFrame({
        "country": country, "muni_id": muni_id, "date": pd.to_datetime(dates),
        "arrivals": counts, "overnights": counts,
    })


class CalendarTests(TestCase):
    def test_calendar_keeps_missing_month_and_all_missing_is_not_zero(self):
        dates = pd.date_range("2024-01-01", periods=3, freq="MS")
        frame = tourism_rows(dates[[0, 2]], [10, 0])
        panel = regular_panel(frame, dates)
        coverage = coverage_sample(panel, dates, min_coverage=0.95)
        self.assertAlmostEqual(coverage["coverage"].iat[0], 2 / 3)
        self.assertFalse(coverage["in_sample"].iat[0])
        total = covered_months(panel, ["country"])
        self.assertTrue(np.isnan(total["overnights"].iat[1]))
        self.assertEqual(total["overnights"].iat[2], 0)

    def test_selection_can_be_based_on_training_months_only(self):
        dates = pd.date_range("2022-01-01", periods=4, freq="MS")
        frame = tourism_rows(dates, [7, 8, 9, np.nan])
        other = tourism_rows(dates, [7, 8, 9, 10])
        first = coverage_sample(regular_panel(frame, dates), dates[:2])
        second = coverage_sample(regular_panel(other, dates), dates[:2])
        pd.testing.assert_frame_equal(first, second)

    def test_partial_annual_total_and_gini(self):
        months = pd.date_range("2024-01-01", periods=12, freq="MS")
        frame = tourism_rows(months, [2] * 11 + [np.nan])
        result = annual_totals(frame, ["country"], ["overnights"])
        self.assertTrue(np.isnan(result["overnights"].iat[0]))
        self.assertTrue(np.isnan(gini(frame["overnights"])))
        self.assertEqual(gini(np.ones(12)), 0)

    def test_december_goes_into_following_winter(self):
        dates = pd.date_range("2023-12-01", periods=4, freq="MS")
        frame = tourism_rows(dates, [1, 2, 3, 4])
        panel = regular_panel(frame, dates)
        self.assertEqual(season_totals(panel, WINTER, (2024,), "total").iat[0], 10)
        panel.loc[panel["month"].eq(12), "overnights"] = np.nan
        self.assertTrue(np.isnan(season_totals(panel, WINTER, (2024,), "total").iat[0]))

    def test_missing_height_is_separate(self):
        heights = pd.Series([np.nan, 599, 600, 999, 1000])
        self.assertEqual(altitude_band(heights).tolist(),
                         ["neznana", "<600 m", "600–999 m", "600–999 m", "≥1000 m"])


class SourceTests(TestCase):
    def test_expanded_comparison_uses_fixed_calendar_and_keeps_suppression(self):
        dates = pd.date_range("2025-01-01", "2026-01-01", freq="MS")
        input_rows = pd.DataFrame({"area_id": "FR", "date": dates, "arrivals": 60.0, "overnights": 120.0})
        input_rows.loc[0, "arrivals"] = np.nan
        input_rows.loc[0, "arrivals_status"] = "|C"
        monthly, annual = hotel_comparison(input_rows)
        self.assertEqual(len(monthly), len(HOTEL_COUNTRIES) * len(MONTHS))
        self.assertTrue(monthly["date"].between(START, END).all())
        self.assertEqual(monthly.loc[monthly["area_id"].eq("FR"), "arrivals_status"].dropna().tolist(), ["|C"])
        france = annual.loc[annual["area_id"].eq("FR") & annual["year"].eq(2025)].iloc[0]
        self.assertEqual(france["overnights"], 1440)
        self.assertTrue(pd.isna(france["arrivals"]))
        self.assertTrue(pd.isna(france["average_stay"]))

    def test_three_area_calendar_and_south_tyrol_source(self):
        original = load_tourism()
        rows = comparison_rows(original)
        self.assertFalse(rows.duplicated(MONTH_KEY).any())
        for _, observed in rows.loc[rows["overnights"].notna()].groupby("country"):
            self.assertListEqual(sorted(observed["date"].unique()), list(MONTHS))
        south_tyrol = rows.loc[rows["country"].eq("IT")]
        self.assertTrue(south_tyrol["muni_id"].str.fullmatch(r"021\d{3}").all())
        self.assertTrue(south_tyrol["source"].eq("ASTAT").all())
        self.assertTrue(rows["date"].between(START, END).all())
        self.assertGreater(len(crosscheck_astat(original)), 0)

    def test_official_series_cover_the_full_window(self):
        official = load_official()
        inside = official.loc[official["scope"].eq("hotel") & official["date"].between(START, END)]
        for country in ("CH", "AT", "IT"):
            selected = inside.loc[inside["area_id"].eq(country)]
            self.assertEqual(selected["overnights"].count(), 156)


class WeatherTests(TestCase):
    def test_weather_snapshot_matches_all_mapped_alpine_municipalities(self):
        geography = read_csv(REFERENCE / "municipal_geography.csv")
        keys = ["country", "muni_id"]
        expected = set(geography.loc[geography["is_alpine"].eq(True), keys].itertuples(index=False, name=None))
        weather = read_csv(REFERENCE / "weather_monthly.csv.gz", parse_dates=["date"])
        self.assertEqual(set(weather[keys].itertuples(index=False, name=None)), expected)
        self.assertFalse(weather.duplicated(MONTH_KEY).any())
        self.assertTrue(weather["date"].between(START, END).all())
        self.assertTrue(weather.groupby(keys)["date"].size().eq(len(MONTHS)).all())

    def test_left_join_flags_absence_and_rejects_duplicate_weather(self):
        dates = pd.date_range("2013-01-01", periods=2, freq="MS")
        panel = tourism_rows(dates, [100, 110]).assign(alpine_sample=True)
        wx = panel[MONTH_KEY].iloc[:1].assign(
            snow_days_10cm=5, temperature_c=1, precipitation_mm=10, snow_height_difference_m=50
        )
        result = join_weather(panel, wx)
        self.assertEqual(result["weather_matched"].tolist(), [True, False])
        self.assertTrue(np.isnan(result["snow_days_10cm"].iat[1]))
        with self.assertRaisesRegex(ValueError, "duplicate key"):
            join_weather(panel, pd.concat([wx, wx]))

    def test_missing_snow_day_is_not_a_zero_or_complete_month(self):
        hourly = np.full((1, len(HOURS)), 0.1)
        hourly[0, 2] = np.nan
        snow, days = summarize_daily(hourly, "snow_depth")["snow_days_10cm"]
        self.assertEqual(days[0, 0], 30)
        self.assertTrue(np.isnan(snow[0, 0]))
        self.assertEqual(snow[0, 1], 28)

    def test_backward_precipitation_counts_midnight_for_the_previous_day(self):
        hourly = np.zeros((1, len(HOURS)))
        hourly[0, 31 * 24] = 4
        totals, _ = summarize_daily(hourly, "precipitation")["precipitation_mm"]
        self.assertEqual(totals[0, 0], 4)
        self.assertEqual(totals[0, 1], 0)

    def test_archive_years_take_precedence_over_their_overlapping_chunks(self):
        chunk_number = (pd.Timestamp("2013-03-01") - pd.Timestamp("1970-01-01")).days // 21
        paths = ["public/year_2013.om", f"public/chunk_{chunk_number}.om"]
        result = archive_files(paths)
        self.assertEqual(result, [("public/year_2013.om", DAYS[0], pd.Timestamp("2014-01-01"))])


class FigureTests(TestCase):
    def test_shared_axes_include_the_largest_area(self):
        import matplotlib.pyplot as plt
        from mos.figures import alpine_monthly

        rows = []
        for country, values in [("CH", [10, 20]), ("AT", [80, 120]), ("IT", [30, 45])]:
            for date, value in zip(MONTHS[:2], values, strict=True):
                rows.append((country, "ASTAT", "hotel", date, value, value, 1))
        monthly = pd.DataFrame(rows, columns=["country", "source", "scope", "date",
                                              "overnights", "overnights_complete", "expected_units"])
        figure = alpine_monthly(monthly)
        try:
            self.assertTrue(all(ax.get_ylim()[1] > 120 for ax in figure.axes))
        finally:
            plt.close(figure)
