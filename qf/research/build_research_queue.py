"""Build the reviewed, immutable development queue for the existing node_research slot."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core/producer"))
import continuing_plan as C
import supply_core as S

# Order is frozen before results. These pins are the original JSON file bytes.
REVIEWED_PROFILES = (
    ("csm_two_day_raw.json", "de4484c1423f85351562cf32638a4c55639d45c668fffbda2382898a0ccc5c51"),
    ("csm_two_day_agreement.json", "da1bdff0a5d43c1ef74ebcd4597e4f6cda7b11718db3f19fe6352a63010dacdf"),
    ("liquidity_wick_absorption.json", "be3c810aead84eb23d8e4cacd18c8597003e2322d579647987cb49572d62c76d"),
    ("liquidity_wick_continuation.json", "7e9732db246218c4fb86ac12d899d4e5d836f8886c21bb225d035e0b578deb98"),
)


RANGE_COMPRESSION_PROFILES = (
    ("range_compression_continuation.json", "33e58ff4a45c7efc874710fa7fac57a7a9c217c022e4add98a8b335632f9e320"),
    ("range_compression_fade.json", "544d0b25d384bbe8fee32fac77a76ef9a21d475efc2d4352a9311337e67e09be"),
)


MARK_PRICE_DEVIATION_PROFILES = (
    ("mark_price_deviation_reversion.json", "1f3539b38831e647b1a633787b2d948ead9273a280b9b412f93d33906148a30b"),
    ("mark_price_deviation_continuation.json", "42a263f4474faec2ea021ee4b24cb32a76a7eaa95348130bc1ae80095e43d7f6"),
)


UTC_HOUR_PROFILES = (
    ('utc_hour_follow.json', '2ccc6290a8cda0879938f58b539b0e55285cd65a5b6d01a7c006d9a7d2c2220d'),
    ('utc_hour_fade.json', 'ca354ad78b7fd029718f4d7a052eb10746f67424e4c36d72b10996019c77a036'),
)

MULTISCALE_BRIDGE_PROFILES = (
    ("multiscale_bridge_batch.json", "b8276b75e6ab211504bf344809964ce005387153fedcef7cc2f70f0d230549a4"),
)

MULTI_ASSET_HORIZON_BUNDLE = (
    "multi_asset_horizon_supply.json",
    "1b9ba8c7c540840a1159532425a994cb3a9cffa82af1dd3515ecdcd1ad9e2edc",
)


def build(directory, *, with_range_compression=False, with_mark_price_deviation=False,
          with_utc_hour=False, with_multiscale_bridge=False, with_multi_asset_horizon=False,
          retain_from=None):
    with_multiscale_bridge = with_multiscale_bridge or with_multi_asset_horizon
    with_utc_hour = with_utc_hour or with_multiscale_bridge
    entries = []
    profiles = REVIEWED_PROFILES + (
        RANGE_COMPRESSION_PROFILES if with_range_compression or with_mark_price_deviation or with_utc_hour else ())
    if with_mark_price_deviation or with_utc_hour:
        profiles += MARK_PRICE_DEVIATION_PROFILES
    if with_utc_hour:
        profiles += UTC_HOUR_PROFILES
    if with_multiscale_bridge:
        profiles += MULTISCALE_BRIDGE_PROFILES
    for name, pin in profiles:
        raw = (directory / name).read_bytes()
        if S.digest(raw) != pin:
            raise ValueError("reviewed_profile_bytes_changed: " + name)
        value = C.research_configuration(json.loads(raw))
        entries.append({"value": value, "sha256": S.digest(S.canonical(value) + b"\n")})
    if with_multi_asset_horizon:
        name, pin = MULTI_ASSET_HORIZON_BUNDLE
        raw = (directory / name).read_bytes()
        if S.digest(raw) != pin:
            raise ValueError("reviewed_profile_bytes_changed: " + name)
        entries.extend(C._profile_queue(json.loads(raw)))
    bundle = {"schema": "fixed_development_queue_v1", "profiles": entries}
    if retain_from is not None:
        order = [entry["sha256"] for entry in entries]
        if retain_from not in order:
            raise ValueError("reviewed_profile_rotation_anchor_required")
        bundle = {"schema": "fixed_development_queue_tail_v1",
                  "profiles": entries[order.index(retain_from):]}
    C._profile_queue(bundle)
    raw = S.canonical(bundle) + b"\n"
    if len(raw) > 32768:
        raise ValueError("research_configuration_bound")
    return raw


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="release build output; an existing different file is refused")
    parser.add_argument("--with-range-compression", action="store_true",
                        help="append the two preregistered compression arms to the original four")
    parser.add_argument("--with-mark-price-deviation", action="store_true",
                        help="append traded/mark deviation arms after the unchanged six")
    parser.add_argument("--with-utc-hour", action="store_true",
                        help="append paired prior-day same-UTC-hour study after the unchanged eight")
    parser.add_argument("--with-multiscale-bridge", action="store_true",
                        help="append the frozen multiscale study after the unchanged ten")
    parser.add_argument("--with-multi-asset-horizon", action="store_true",
                        help="append the reviewed multi-asset studies to the prior declared order")
    parser.add_argument("--retain-from", metavar="PROFILE_SHA256",
                        help="emit a queue tail from a profile in the prior published order")
    args = parser.parse_args()
    output = args.output
    raw = build(ROOT / "producer/research_profiles", with_range_compression=args.with_range_compression,
                with_mark_price_deviation=args.with_mark_price_deviation, with_utc_hour=args.with_utc_hour,
                with_multiscale_bridge=args.with_multiscale_bridge,
                with_multi_asset_horizon=args.with_multi_asset_horizon, retain_from=args.retain_from)
    S.exclusive(output, raw)
    print(S.digest(raw), output)
