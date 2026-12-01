import unittest
from sol_test.derivative_windows import _series, build_derivative_windows

class RubikSeriesTests(unittest.TestCase):
    def test_normalizes_rubik_array_rows(self):
        ds={"status":"ok","data":[["1000","2.1","1.8"]]}
        rows=_series(ds,"long_short_accounts")
        self.assertEqual(rows[0]["ratio"],"1.8")

    def test_builds_metrics_from_history_arrays(self):
        start=1_800_000_000_000
        candles=[]
        for i in range(31):
            ts=start+i*300_000
            candles.append({"ts":ts,"open":100+i,"high":101+i,"low":99+i,"close":100+i,"confirmed":True})
        taker=[[str(start+i*300_000),"120","150"] for i in range(31)]
        oi=[[str(start+i*300_000),"1000","10","100000"] for i in range(31)]
        ratio=[[str(start+i*300_000),"1.25"] for i in range(31)]
        snapshot={"candles":{"5m":candles},"rubik":{
            "taker_volume":{"status":"ok","data":taker},
            "open_interest_history":{"status":"ok","data":oi},
            "long_short_accounts":{"status":"ok","data":ratio},
            "top_trader_accounts":{"status":"ok","data":ratio},
            "top_trader_positions":{"status":"ok","data":ratio},
        }}
        windows=build_derivative_windows(snapshot)
        self.assertAlmostEqual(windows["5m"]["price_change_pct"],(130/129-1)*100,places=5)
        self.assertEqual(windows["5m"]["taker_net_volume"],30.0)
        self.assertIsNotNone(windows["5m"]["oi_usd_change_pct"])
        self.assertEqual(windows["2H"]["long_short_accounts_ratio"],1.25)

if __name__=="__main__":
    unittest.main()
