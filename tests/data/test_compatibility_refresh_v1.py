"""Public sizing refresh: synthetic HTTPS responses only, never sends orders."""
from datetime import datetime,timezone,timedelta
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch,MagicMock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from producer import engineering_client_v1 as c
from producer.market_compatibility_v1 import evaluate
from producer.contract_v1 import ContractError
NOW=datetime(2026,10,23,12,3,tzinfo=timezone.utc)

def symbol(name,cost=None):
    step="0.001" if name=="ETHUSDT" else "0.01"
    return {"symbol":name,"baseAsset":"ETH" if name=="ETHUSDT" else "BNB","quoteAsset":"USDT","marginAsset":"USDT",
        "status":"TRADING","contractType":"PERPETUAL","orderTypes":["MARKET","LIMIT"],"filters":[
        {"filterType":"LOT_SIZE","minQty":step,"maxQty":"10000","stepSize":step},
        {"filterType":"MARKET_LOT_SIZE","minQty":step,"maxQty":"10000","stepSize":step},
        {"filterType":"MIN_NOTIONAL","notional":cost or ("20" if name=="ETHUSDT" else "5")}]}
def quote(name,when=NOW):
    return {"symbol":name,"askPrice":"2400" if name=="ETHUSDT" else "748",
        "bidPrice":"2399.9" if name=="ETHUSDT" else "747.9","time":int(when.timestamp())*1000}
class Data:
    def __init__(self,eth="20",bnb="5",eth_quote=None):
        self.calls=[];self.eth_quote=eth_quote or quote("ETHUSDT")
        self.info={"serverTime":int((NOW-timedelta(hours=1)).timestamp())*1000,
            "symbols":[symbol("ETHUSDT",eth),symbol("BNBUSDT",bnb)]}
    def read(self,path,maximum):
        self.calls.append((path,maximum))
        if path==c.PUBLIC_INFO:return json.dumps(self.info).encode()
        if path==c.PUBLIC_QUOTE+"ETHUSDT":return json.dumps(self.eth_quote).encode()
        if path==c.PUBLIC_QUOTE+"BNBUSDT":return json.dumps(quote("BNBUSDT")).encode()
        raise AssertionError("unapproved path")

class Compatibility(unittest.TestCase):
    def test_eth_preferred_no_bnb_query_min_qty_fits_fixed_fifty(self):
        data=Data();result=c.refresh_compatibility(data,clock=lambda:NOW)
        self.assertEqual(result["selected"],"ETHUSDT")
        self.assertEqual(len(data.calls),2);self.assertEqual(result["attempts"][0]["quantity"],"0.010")
        self.assertTrue(result["no_order_sent"]);self.assertFalse(result["test_live_authorization"])

    def test_only_proven_eth_incompatibility_uses_bnb_and_both_failure_is_bounded(self):
        data=Data(eth="100")
        result=c.refresh_compatibility(data,clock=lambda:NOW)
        self.assertEqual(result["selected"],"BNBUSDT");self.assertEqual(len(data.calls),3)
        self.assertEqual(result["attempts"][0]["reason"],"market_minimum_exceeds_cap")
        self.assertEqual(result["attempts"][1]["quantity"],"0.02")
        result=c.refresh_compatibility(Data(eth="100",bnb="100"),clock=lambda:NOW)
        self.assertEqual(result["state"],"BLOCKED_INCOMPATIBLE");self.assertEqual(len(result["attempts"]),2)

    def test_rule_received_time_not_stale_exchange_info_server_time(self):
        result=c.refresh_compatibility(Data(),clock=lambda:NOW)
        row=result["attempts"][0]
        self.assertEqual(row["rules_observed_at"],c.stamp(NOW))
        self.assertEqual(row["exchange_info_server_time_ms"],str(int((NOW-timedelta(hours=1)).timestamp())*1000))
        self.assertEqual(row["rules_time_semantics"],"HTTP_FETCH_TIME_NOT_RULE_CHANGE_TIME")

    def test_stale_future_missing_wrong_symbol_quotes_not_refreshed_or_fallback(self):
        for value in (quote("ETHUSDT",NOW-timedelta(seconds=31)),quote("ETHUSDT",NOW+timedelta(seconds=31)),
                      {k:v for k,v in quote("ETHUSDT").items()if k!="time"},quote("BNBUSDT")):
            data=Data(eth_quote=value)
            with self.subTest(value=value),self.assertRaises(ContractError):c.refresh_compatibility(data,clock=lambda:NOW)
            self.assertEqual(len(data.calls),2)

    def test_old_rules_after_slow_fetch_not_freshened(self):
        later=NOW+timedelta(seconds=301)
        data=Data(eth_quote=quote("ETHUSDT",later))
        clock=iter([NOW,later,later])
        with self.assertRaisesRegex(ContractError,"compatibility_unknown"):
            c.refresh_compatibility(data,clock=lambda:next(clock))
        self.assertEqual(len(data.calls),2)

    def test_unknown_public_network_or_malformed_rules_not_bnb_fallback(self):
        data=Data();data.info["symbols"].append(symbol("ETHUSDT"))
        with self.assertRaisesRegex(ContractError,"duplicate"):c.refresh_compatibility(data,clock=lambda:NOW)
        data=MagicMock();data.read.side_effect=ContractError("client_public_transport_unknown")
        with self.assertRaisesRegex(ContractError,"transport_unknown"):c.refresh_compatibility(data,clock=lambda:NOW)
        self.assertEqual(data.read.call_count,1)

    def test_compat_cli_needs_no_hub_key_and_never_calls_private_transport(self):
        with tempfile.TemporaryDirectory() as td:
            out=Path(td).resolve()/"out"
            with patch.object(c,"PublicHTTPS",return_value=Data()),patch.object(c,"now",return_value=NOW),patch.object(c,"read_key") as key,patch.object(c,"FixedHTTPS") as hub:
                result=c.cli(["compat-refresh","--outbox",str(out)])
            key.assert_not_called();hub.assert_not_called()
            self.assertEqual(result["selected"],"ETHUSDT");self.assertEqual(len(list(out.glob("*.json"))),1)

    def test_public_transport_fixed_host_no_redirect_no_order_endpoint(self):
        value=c.PublicHTTPS();connection=MagicMock();response=MagicMock()
        response.status=200;response.getheader.return_value="identity";response.read.return_value=b'{}'
        connection.getresponse.return_value=response
        with patch.object(c.http.client,"HTTPSConnection",return_value=connection) as connect:
            self.assertEqual(value.read(c.PUBLIC_QUOTE+"ETHUSDT",4096),b'{}')
        self.assertEqual(connect.call_args.args,("fapi.binance.com",443))
        self.assertEqual(connection.request.call_args.args[:2],("GET",c.PUBLIC_QUOTE+"ETHUSDT"))
        self.assertNotIn("authorization",{k.lower()for k in connection.request.call_args.kwargs["headers"]})
        for path in ("/fapi/v1/order","https://example.invalid/","/fapi/v1/ticker/bookTicker?symbol=BTCUSDT"):
            with self.assertRaisesRegex(ContractError,"scope"):value.read(path,4096)
        response.status=302
        with patch.object(c.http.client,"HTTPSConnection",return_value=connection),self.assertRaisesRegex(ContractError,"http_rejected"):
            value.read(c.PUBLIC_INFO,c.PUBLIC_LIMIT)

    def test_step_and_filter_duplicate_unknowns_reject_and_cap_never_relaxes(self):
        for change in (lambda x:x["filters"].append(dict(x["filters"][0])),
                       lambda x:x["filters"][0].update(stepSize="0"),
                       lambda x:x.update(contractType="CURRENT_QUARTER")):
            info=symbol("ETHUSDT");change(info)
            with self.assertRaises(ContractError):
                evaluate(info,quote("ETHUSDT"),rules_observed_at=c.stamp(NOW),quote_observed_at=c.stamp(NOW),now=NOW)
        with self.assertRaises(ContractError):
            evaluate(symbol("ETHUSDT"),quote("ETHUSDT"),rules_observed_at=c.stamp(NOW),quote_observed_at=c.stamp(NOW),now=NOW,cap="51")

    def test_malformed_order_type_or_filter_type_is_fixed_contract_error(self):
        for change in (lambda x:x.update(orderTypes=None),lambda x:x["filters"][0].update(filterType=[])):
            info=symbol("ETHUSDT");change(info)
            with self.assertRaises(ContractError):
                evaluate(info,quote("ETHUSDT"),rules_observed_at=c.stamp(NOW),quote_observed_at=c.stamp(NOW),now=NOW)

if __name__=="__main__":unittest.main()

