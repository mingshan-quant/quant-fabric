"""Numerical checkpoint tests. Native cases need sklearn/datasieve; no venue or model DB."""
import copy
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import numpy as np
import pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from qf.research import freqai_research as F

NATIVE = all(importlib.util.find_spec(n) is not None for n in ("sklearn", "datasieve", "cloudpickle"))


def numerical_fixture(clip=False):
    body = dict(schema="QF_RIDGE_AFFINE_V1", features=list(F.AFFINE_FEATURES),
        targets=list(F.AFFINE_LABELS), input_dtype="float64", support=[True]*7,
        coefficients=[[float(i == j) for i in range(7)] for j in range(4)],
        intercept=[.1, -.2, .3, -.4],
        feature_scaler=dict(scale=[2.]*7, min=[-1.]*7, clip=clip, feature_range=[-1, 1]),
        label_scaler=dict(scale=[2., 4., 5., 10.], min=[-1.]*4, clip=True, feature_range=[-1, 1]))
    return dict(body, export_sha256=F.digest(body))


class Numerical(unittest.TestCase):
    def test_fixed_float64_operation_order_and_input_untouched(self):
        x = np.array([[0., .25, .5, 1., 2., 3., 4.]], dtype="float64"); original=x.copy()
        # Independent scalar calculation, including label inverse with clip=True.
        np.testing.assert_allclose(F.affine_predict(numerical_fixture(), x),
            np.array([[.05, .075, .26, .16]]), rtol=0, atol=1e-15)
        np.testing.assert_array_equal(x, original)
        self.assertGreater(F.affine_predict(numerical_fixture(), x * 10)[0, 3], 1)

    def test_feature_clipping_and_label_inverse_does_not_clip(self):
        x = np.array([[-2., -.5, 2., 5., 0., 0., 0.]], dtype="float64")
        np.testing.assert_allclose(F.affine_predict(numerical_fixture(True), x),
            [[.05, -.05, .46, .16]], rtol=0, atol=1e-15)

    def test_corruption_wrong_order_float32_and_nonfinite_are_not_silently_supported(self):
        export=numerical_fixture(); x=np.ones((3, 7), dtype="float64")
        broken=copy.deepcopy(export);broken["coefficients"][0][0]=999
        with self.assertRaisesRegex(ValueError, "digest"): F.affine_predict(broken, x)
        with self.assertRaisesRegex(ValueError, "feature_order"):
            F.affine_predict(export, pd.DataFrame(x, columns=list(reversed(F.AFFINE_FEATURES))))
        for value in (x.astype("float32"), x[:, :6], x * np.nan, x * np.inf):
            with self.assertRaisesRegex(ValueError, "finite_float64"):
                F.affine_predict(export, value)

    def test_atomic_publish_same_source_is_unchanged_and_conflict_preserves_original(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp); body={k:v for k,v in numerical_fixture().items() if k!="export_sha256"}
            first=F._publish_affine(folder,"cb_eth_123",body,lambda:True)
            path=Path(first["path"]); raw=path.read_bytes(); stamp=path.stat().st_mtime_ns
            self.assertEqual(F._publish_affine(folder,"cb_eth_123",body,lambda:True)["status"],"UNCHANGED")
            self.assertEqual(path.stat().st_mtime_ns, stamp)
            body["coefficients"][0][0]=2.
            with self.assertRaisesRegex(ValueError,"existing_version_changed"):
                F._publish_affine(folder,"cb_eth_123",body,lambda:True)
            self.assertEqual(path.read_bytes(), raw);self.assertEqual(list(folder.glob("*.tmp")),[])

    def test_changed_source_before_publish_leaves_no_partial_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            with self.assertRaisesRegex(ValueError,"native_or_source_changed"):
                F._publish_affine(folder,"cb_eth_123",dict(schema="TEST"),lambda:False)
            self.assertEqual(list(folder.iterdir()),[])


@unittest.skipUnless(NATIVE, "actual sklearn/datasieve/cloudpickle unavailable; native parity NOT run")
class NativePipeline(unittest.TestCase):
    """Real fitted Ridge/DS pipelines. Temporary own artifacts, no API/untrusted pickle."""
    def setUp(self):
        import cloudpickle
        from sklearn.linear_model import Ridge
        from sklearn.preprocessing import MinMaxScaler
        from datasieve.pipeline import Pipeline
        from datasieve.transforms import VarianceThreshold, SKLearnWrapper
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.folder=Path(self.tmp.name);self.pair="ETH/USDT:USDT";self.version="cb_eth_1794433240"
        rng=np.random.default_rng(14510)
        self.x=pd.DataFrame(rng.normal(size=(128,7)), columns=F.AFFINE_FEATURES)
        self.y=pd.DataFrame(self.x.to_numpy() @ rng.normal(size=(7,4))*.01,
            columns=F.AFFINE_LABELS)
        self.fp=Pipeline([("const",VarianceThreshold(threshold=0)),
            ("scaler",SKLearnWrapper(MinMaxScaler(feature_range=(-1,1))))])
        self.lp=Pipeline([("scaler",SKLearnWrapper(MinMaxScaler(feature_range=(-1,1))))])
        xf,_,_=self.fp.fit_transform(self.x);yf,_,_=self.lp.fit_transform(self.y)
        self.ridge=Ridge(alpha=1., fit_intercept=True, solver="lsqr", tol=.0001).fit(xf,yf)
        data=dict(model_filename=self.version,data_path=str(self.folder),
            training_features_list=list(F.AFFINE_FEATURES),label_list=list(F.AFFINE_LABELS),
            extra_returns_per_train={})
        self.dk=SimpleNamespace(pair=self.pair,model_filename=self.version,data_path=self.folder,
            training_features_list=list(F.AFFINE_FEATURES),label_list=list(F.AFFINE_LABELS),
            feature_pipeline=self.fp,label_pipeline=self.lp,data=data,
            data_dictionary={"prediction_features":xf})
        self.config=dict(timeframe="1m",strategy="QFMinuteMultiTarget",freqaimodel="QFMultiTargetRegressor",
            freqai=dict(identifier="TEST_EXISTING_ID",model_training_parameters=dict(alpha=1.)),
            qf_freqai=dict(horizons=[5,15,60,240]), exchange=dict(key="TEST_NOT_EXPORTABLE"))
        self.dd=SimpleNamespace(pair_dict={self.pair:dict(model_filename=self.version,
            trained_timestamp=1794433240,data_path=str(self.folder))},
            model_dictionary={self.pair:self.ridge},meta_data_dictionary={self.pair:
                dict(metadata=data,feature_pipeline=self.fp,label_pipeline=self.lp)})
        self.dd.get_pair_dict_info=lambda pair:(self.dd.pair_dict[pair]["model_filename"],
            self.dd.pair_dict[pair]["trained_timestamp"])
        self.model=SimpleNamespace(model=self.ridge,dd=self.dd,config=self.config,live=True)
        for suffix,obj in (("model.joblib",self.ridge),("feature_pipeline.pkl",self.fp),("label_pipeline.pkl",self.lp)):
            (self.folder/f"{self.version}_{suffix}").write_bytes(cloudpickle.dumps(obj))
        (self.folder/f"{self.version}_metadata.json").write_text(json.dumps(data))
        self.native={p.name:p.read_bytes() for p in self.folder.iterdir()}

    def exported(self):
        result=F.export_loaded_affine(self.model,self.dk)
        self.assertIn(result["status"],("WRITTEN","UNCHANGED"),result)
        return json.loads(Path(result["path"]).read_bytes())

    @unittest.skipUnless(importlib.util.find_spec("freqtrade"), "official Freqtrade unavailable; cold load NOT run")
    def test_native_cold_load_exports_without_populating_metadata_cache(self):
        from freqtrade.freqai.data_drawer import FreqaiDataDrawer
        drawer=FreqaiDataDrawer.__new__(FreqaiDataDrawer)
        drawer.pair_dict=copy.deepcopy(self.dd.pair_dict)
        drawer.meta_data_dictionary={};drawer.model_dictionary={};drawer.model_type="joblib"
        self.dk.live=True;self.model.dd=drawer
        self.model.model=drawer.load_data(self.pair,self.dk)
        self.assertEqual(drawer.meta_data_dictionary,{})
        self.assertIsNot(self.model.model,self.ridge)
        self.assertIsNot(self.dk.feature_pipeline,self.fp)
        export=self.exported();test=self.x.tail(8)
        scaled,_,_=self.dk.feature_pipeline.transform(test,outlier_check=True)
        native,_,_=self.dk.label_pipeline.inverse_transform(pd.DataFrame(
            self.model.model.predict(scaled),columns=F.AFFINE_LABELS))
        np.testing.assert_allclose(F.affine_predict(export,test),np.asarray(native),**export["parity_tolerance"])
        self.assertEqual(export["features"],list(F.AFFINE_FEATURES))
        self.assertEqual(export["targets"],list(F.AFFINE_LABELS))
        self.assertEqual(F.export_loaded_affine(self.model,self.dk)["status"],"UNCHANGED")
        self.assertEqual(drawer.meta_data_dictionary,{})
        for name,raw in self.native.items():self.assertEqual((self.folder/name).read_bytes(),raw)

    def test_cold_loaded_pipeline_replacement_before_publish_is_rejected(self):
        self.dd.meta_data_dictionary.clear();publish=F._publish_affine
        for name in ("feature_pipeline","label_pipeline"):
            original=getattr(self.dk,name)
            def changed(*args):
                setattr(self.dk,name,copy.deepcopy(original))
                return publish(*args)
            with self.subTest(pipeline=name),patch.object(F,"_publish_affine",side_effect=changed):
                result=F.export_loaded_affine(self.model,self.dk)
            self.assertEqual(result["status"],"UNSUPPORTED")
            self.assertIn("loaded_binding_changed",result["reason"])
            self.assertEqual(list(self.folder.glob("*_qf_affine_export.json")),[])
            self.assertEqual(list(self.folder.glob("*.tmp")),[])
            setattr(self.dk,name,original)

    def test_native_pipeline_values_and_all_four_signal_decisions_match(self):
        for clipping in (False,True):
            with self.subTest(clip=clipping):
                self.fp.steps[1][1]._skl.clip=clipping
                self.lp.steps[0][1]._skl.clip=True
                # Refresh own fixture checkpoint for this separate source configuration.
                import cloudpickle
                for name,pipe in (("feature",self.fp),("label",self.lp)):
                    (self.folder/f"{self.version}_{name}_pipeline.pkl").write_bytes(cloudpickle.dumps(pipe))
                target=self.folder/f"{self.version}_qf_affine_export.json";target.unlink(missing_ok=True)
                export=self.exported()
                test=pd.concat([self.x.tail(8),self.x.tail(8)*20],ignore_index=True)
                scaled,mask,_=self.fp.transform(test,outlier_check=True)
                native,_,_=self.lp.inverse_transform(pd.DataFrame(self.ridge.predict(scaled),columns=F.AFFINE_LABELS))
                frozen=F.affine_predict(export,test)
                np.testing.assert_allclose(frozen,np.asarray(native),**export["parity_tolerance"])
                costs=dict(complete=True,source_ref="TEST_ONLY_BILATERAL_FEES",observed_at="2026-11-11T00:00Z",
                    valid_until="2026-11-12T00:00Z",**{side:dict(entry_fee_rate=.0005,
                    exit_fee_rate=.0005,funding_cost_rate=0.) for side in ("long","short")})
                signal=lambda a:[[F.signal_direction(v,int(mask[i]),costs,"2026-11-11T01:00Z")
                    for v in row] for i,row in enumerate(np.asarray(a))]
                self.assertEqual(signal(native),signal(frozen))
                self.assertEqual(export["features"],list(F.AFFINE_FEATURES))
                self.assertEqual(export["targets"],list(F.AFFINE_LABELS))
                self.assertEqual(export["identifier"],"TEST_EXISTING_ID")
                self.assertNotIn("TEST_NOT_EXPORTABLE",json.dumps(export))

    def test_each_native_file_hash_is_bound_and_same_source_does_not_add_trials(self):
        trial=self.folder/"qfthin_research.jsonl";trial.write_bytes(b'OLD_TEST_TRIAL\n')
        self.config["freqai"]["extra_returns_per_train"]=self.dk.data["extra_returns_per_train"]
        F.record_prediction_metadata(self.model,self.dk,1794433250.)
        export=self.exported();path=self.folder/f"{self.version}_qf_affine_export.json"
        raw=path.read_bytes();stamp=path.stat().st_mtime_ns
        for item in export["native_files"].values():
            self.assertEqual(item["sha256"],F.digest(self.native[item["filename"]]))
        F.record_prediction_metadata(self.model,self.dk,1794433310.)
        self.assertEqual(F.export_loaded_affine(self.model,self.dk)["status"],"UNCHANGED")
        self.assertEqual(path.read_bytes(),raw);self.assertEqual(path.stat().st_mtime_ns,stamp)
        self.assertEqual(trial.read_bytes(),b'OLD_TEST_TRIAL\n')
        self.assertEqual(len(list(self.folder.glob("*_qf_affine_export.json"))),1)
        self.assertEqual(list(self.folder.glob("*.tmp")),[])
        for name,old in self.native.items():self.assertEqual((self.folder/name).read_bytes(),old)

    def test_missing_or_changed_pipeline_and_metadata_are_not_exported(self):
        for name,raw in self.native.items():
            with self.subTest(missing=name):
                path=self.folder/name;path.unlink()
                self.assertEqual(F.export_loaded_affine(self.model,self.dk)["status"],"UNSUPPORTED")
                self.assertEqual(list(self.folder.glob("*_qf_affine_export.json")),[])
                path.write_bytes(raw)
        export=self.exported();path=self.folder/f"{self.version}_qf_affine_export.json";old=path.read_bytes()
        native=self.folder/f"{self.version}_feature_pipeline.pkl"
        native.write_bytes(native.read_bytes()+b"CHANGED_TEST_BYTES")
        result=F.export_loaded_affine(self.model,self.dk)
        self.assertEqual(result["status"],"UNSUPPORTED");self.assertIn("existing_version_changed",result["reason"])
        self.assertEqual(path.read_bytes(),old)

    def test_changed_on_disk_model_cannot_be_bound_to_stale_loaded_parameters(self):
        import cloudpickle
        disk=copy.deepcopy(self.ridge);disk.coef_[0,0]+=1.
        (self.folder/f"{self.version}_model.joblib").write_bytes(cloudpickle.dumps(disk))
        result=F.export_loaded_affine(self.model,self.dk)
        self.assertEqual(result["status"],"UNSUPPORTED")
        self.assertIn("loaded_numeric_state_mismatch",result["reason"])
        self.assertEqual(list(self.folder.glob("*_qf_affine_export.json")),[])

    def test_dropped_columns_extra_steps_wrong_dtype_and_retraining_race_reject(self):
        self.fp.steps[0][1].mask[0]=False
        self.assertEqual(F.export_loaded_affine(self.model,self.dk)["status"],"UNSUPPORTED")
        self.fp.steps[0][1].mask[0]=True
        self.fp.steps.append(("unknown",self.fp.steps[1][1]))
        self.assertEqual(F.export_loaded_affine(self.model,self.dk)["status"],"UNSUPPORTED")
        self.fp.steps.pop()
        self.ridge.coef_=self.ridge.coef_.astype("float32")
        self.assertEqual(F.export_loaded_affine(self.model,self.dk)["status"],"UNSUPPORTED")
        self.ridge.coef_=self.ridge.coef_.astype("float64")
        self.dd.pair_dict[self.pair]["model_filename"]="cb_eth_1794433241"
        result=F.export_loaded_affine(self.model,self.dk)
        self.assertEqual(result["status"],"UNSUPPORTED");self.assertIn("loaded_binding_changed",result["reason"])
        self.assertEqual(list(self.folder.glob("*_qf_affine_export.json")),[])

    @unittest.skipUnless(importlib.util.find_spec("freqtrade"), "official Freqtrade unavailable; wrapper NOT run")
    def test_real_base_prediction_is_preserved_when_export_is_unsupported(self):
        from producer.freqai.QFMultiTargetRegressor import QFMultiTargetRegressor
        # Actual official BaseRegressionModel.predict + fitted native pipelines, not full model init.
        model=QFMultiTargetRegressor.__new__(QFMultiTargetRegressor)
        model.__dict__.update(vars(self.model));model.CONV_WIDTH=1
        self.dk.find_features=lambda frame:None  # Clean already-ordered feature input boundary only.
        self.dk.filter_features=lambda frame,names,training_filter=False:(frame.loc[:,names],None)
        test=self.x.tail(5).copy();scaled,mask,_=self.fp.transform(test,outlier_check=True)
        expected,_,_=self.lp.inverse_transform(pd.DataFrame(self.ridge.predict(scaled),columns=F.AFFINE_LABELS))
        (self.folder/f"{self.version}_feature_pipeline.pkl").unlink()  # Export failure, valid in-memory inference.
        result,actual_mask=model.predict(test,self.dk)
        np.testing.assert_array_equal(result,expected);np.testing.assert_array_equal(actual_mask,mask)
        self.assertEqual(model._qf_affine_status[1],"UNSUPPORTED")
        self.assertEqual(self.dk.data["extra_returns_per_train"]["qf_model_version"],self.version)
        self.assertEqual(list(self.folder.glob("*_qf_affine_export.json")),[])


if __name__ == "__main__":unittest.main()
