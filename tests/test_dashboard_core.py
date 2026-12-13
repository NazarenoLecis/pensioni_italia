"""Verifiche offline delle tavole effettivamente utilizzate dalla dashboard."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "src"))
import build_dashboard_core_data as core
from run_quality_checks import check_distribution_band_boundaries


class DashboardDataTest(unittest.TestCase):
    def test_open_and_closed_labels(self):
        for label in ["3.000,00 e oltre", "3000,00 e più", "3.000+"]:
            self.assertEqual(core.class_bounds(label), (3000, None))
        self.assertEqual(core.class_bounds("da 3.000,00 a 3.499,99"), (3000, 3499.99))
        self.assertEqual(core.class_bounds("3.500–3.999,99"), (3500, 3999.99))
        self.assertEqual(core.class_bounds("Fino a 499,99"), (0, 499.99))
        self.assertEqual(core.class_bounds("Totale"), (None, None))

    def test_additional_tax_only_when_net_irpef_is_positive(self):
        for year in (2023, 2024, 2025):
            for gross in (3756, 8500):
                self.assertEqual(core.estimated_net_pension_income(gross, year), gross)
        # 12.000 lordi, 2.760 di IRPEF lorda, detrazione e addizionali stimate.
        expected = 12_000 - 2_760 + (700 + 1255 * 16_000 / 19_500) - 252
        self.assertAlmostEqual(core.estimated_net_pension_income(12_000, 2025), expected)

    def test_tables_6_and_7(self):
        annual = [{"anno": 2025, "area": "Italia - complessivi", "indicatore_id": "pensionati", "valore": 1},
                  {"anno": 2025, "area": "Italia - INPS", "indicatore_id": "pensionati", "valore": 15_794_919}]
        distribution = []
        core.build_casellario(annual, distribution, [])
        self.assertEqual([r["valore"] for r in annual if r["indicatore_id"] == "pensionati" and r["anno"] == 2025],
                         [15_794_919, 16_405_073])
        df = pd.DataFrame(distribution)
        self.assertEqual(check_distribution_band_boundaries(df)[0]["stato"], "ok")
        for year, n, people, last, last_people in [
            (2024, 23_015_011, 16_305_880, 363_468, 450_067),
            (2025, 23_181_898, 16_405_073, 384_730, 477_654),
        ]:
            for scope, total, tail in [("pensioni", n, last), ("pensionati", people, last_people)]:
                rows = df.query("anno == @year and popolazione == @scope and sesso == 'Totale' and unita == 'numero'")
                self.assertEqual(rows.classe_importo_min.tolist(), list(range(0, 5001, 500)))
                self.assertEqual(rows.valore.sum(), total)
                self.assertEqual(rows.iloc[-1].valore, tail)
                self.assertTrue(pd.isna(rows.iloc[-1].classe_importo_max))
        bad = df.copy()
        bad.loc[bad.classe_importo_min == 5000, "classe_importo_max"] = 0
        self.assertNotEqual(check_distribution_band_boundaries(bad)[0]["stato"], "ok")

        for missing in [0, 3500, 5000]:
            broken = df[df.classe_importo_min != missing]
            self.assertNotEqual(check_distribution_band_boundaries(broken)[0]["stato"], "ok")

    def test_regional_counts(self):
        regions = []
        core.build_region_bridge_2017_2019(regions, [])
        self.assertEqual(len(regions), 60)
        frame = pd.DataFrame(regions)
        self.assertEqual(frame.groupby("anno").valore.sum().tolist(), [15_106_150, 15_063_379, 15_104_135])
        self.assertEqual(frame.query("anno == 2019 and nome_territorio == 'Lombardia'").valore.item(), 2_525_913)

    def test_liquidated_counts(self):
        csv = ("Anno decorrenza;Sesso;Classe eta;Numero pensioni\n"
               "2014;Femmine;60 - 64;21.572\n2014;Femmine;40 - 49;529\n"
               "2014;Femmine;Totale;55.092\n2014;Totale;60 - 64;28.028\n")
        rows = []
        with patch.object(core, "open_data_resource_url", return_value="file.csv"), \
             patch.object(core, "request_bytes", side_effect=[csv.encode(), csv.splitlines()[0].encode()]):
            core.build_liquidation_age_distribution_from_open_data(rows, [])
        self.assertEqual([r["valore"] for r in rows], [529, 21_572])

    def test_interpolation_starts_at_last_observation(self):
        rows = [dict(anno=year, gruppo_gestione="ex_dipendenti_pubblici",
                     valore=value, indicatore_id="pensioni_vigenti")
                for year, value in [(2017, 100), (2018, 200), (2022, 240)]]
        core.interpolate_management_gap(rows, [])
        self.assertEqual([r["valore"] for r in rows[3:]], [210, 220, 230])


if __name__ == "__main__":
    unittest.main()
