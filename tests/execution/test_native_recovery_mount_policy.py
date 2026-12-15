"""Same-run recovery reads only a bounded policy that names the official image.

Its JSON is at most 50,000 bytes before and after canonical encoding, with
no repeated key or non-finite number. The immutable configuration is the
selected package and limits, without the local preflight hash. The mount
policy names exactly the official nine-layer read-only overlay at the
engine root and the site-packages bind from that same overlay, one to
eleven earlier state images of other packages sized 32 to 256 MiB, and the
original state image by device and inode. Synthetic values only; nothing
is mounted, run or traded.
"""
from pathlib import Path
import copy
import json
import sys
import unittest

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))
import executor.native_recovery_v1 as recovery
from producer.contract_v1 import ContractError

ENGINE = '/srv/engines/ft/rootfs'
SITE = '/home/ftuser/.local/lib/python3.14/site-packages'
SELECTED = 'a' * 64
LAYERS = '/var/lib/containers/storage/overlay/'
MIB = 1024 ** 2


def layer(n):
    digest = '%064x' % (n + 1)
    return dict(path=LAYERS + digest + '/diff', resolved=LAYERS + digest + '/diff', uid=0, mode='0o555',
                dev=1, inode=n + 1)


class MountPolicy(unittest.TestCase):
    def setUp(self):
        self.cfg = dict(limits=dict(execution_profile=dict(engine=dict(rootfs=ENGINE))))
        lowers = [layer(n) for n in range(9)]
        lowers[0]['path'] = LAYERS + 'l/' + 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'
        lowers[1]['path'] = LAYERS + 'l/' + '234567ABCDEFGHIJKLMNOPQRST'
        self.policy = dict(
            selected_package_sha256=SELECTED,
            readonly_mounts=[dict(kind='overlay', target=ENGINE, lowerdirs=lowers),
                             dict(kind='bind', target='/srv/engines/ft/official-site', source=ENGINE + SITE,
                                  root=SITE)],
            historical_state_mounts=[dict(package_sha256='b' * 64, bytes=64 * MIB, dev=1, inode=1)],
            state_image_identity=dict(dev=1, inode=1))

    def accepted(self, policy=None):
        self.assertIsNone(recovery._mount_policy(policy or self.policy, self.cfg))

    def refused(self, why, policy=None):
        with self.assertRaises(ContractError) as caught:
            recovery._mount_policy(policy or self.policy, self.cfg)
        self.assertEqual(str(caught.exception), 'native_recovery_' + why)

    def changed(self, why, edit):
        policy = copy.deepcopy(self.policy)
        edit(policy)
        self.refused(why, policy)

    def overlay(self, policy):
        return policy['readonly_mounts'][0]

    def bind(self, policy):
        return policy['readonly_mounts'][1]

    def test_the_official_recipe_is_accepted(self):
        self.accepted()
        policy = copy.deepcopy(self.policy)
        policy['historical_state_mounts'] = [dict(package_sha256='%064x' % (n + 100), bytes=bound, dev=1, inode=1)
                                             for n, bound in enumerate([32 * MIB, 256 * MIB] + [100 * MIB] * 9)]
        self.accepted(policy)

    def test_exactly_two_read_only_mounts(self):
        for rows in (tuple(self.policy['readonly_mounts']), self.policy['readonly_mounts'][:1],
                     self.policy['readonly_mounts'] * 2, self.policy['readonly_mounts'] + [{}], {}):
            with self.subTest(rows=type(rows).__name__ + str(len(rows))):
                self.changed('official_two_mounts', lambda p: p.update(readonly_mounts=rows))

    def test_the_overlay_is_the_engine_root_with_nine_layers(self):
        edits = dict(not_dict=lambda p: p['readonly_mounts'].__setitem__(0, list(self.overlay(p).items())),
                     extra=lambda p: self.overlay(p).update(options='ro'),
                     missing=lambda p: self.overlay(p).pop('target'),
                     kind=lambda p: self.overlay(p).update(kind='bind'),
                     target=lambda p: self.overlay(p).update(target=ENGINE + '/'),
                     tuple_layers=lambda p: self.overlay(p).update(lowerdirs=tuple(self.overlay(p)['lowerdirs'])),
                     eight=lambda p: self.overlay(p)['lowerdirs'].pop(),
                     ten=lambda p: self.overlay(p)['lowerdirs'].append(layer(20)))
        for name, edit in edits.items():
            with self.subTest(name):
                self.changed('official_overlay_recipe', edit)

    def test_each_layer_has_exactly_its_identity_fields(self):
        for name, edit in dict(not_dict=lambda v: v.clear() or v.update(x=1),
                               extra=lambda v: v.update(gid=0), missing=lambda v: v.pop('inode')).items():
            for index in (0, 8):
                with self.subTest(name, index=index):
                    self.changed('official_layer_fields', lambda p: edit(self.overlay(p)['lowerdirs'][index]))
        self.changed('official_layer_fields', lambda p: self.overlay(p)['lowerdirs'].__setitem__(3, 'layer'))

    def test_each_layer_is_a_root_owned_read_only_container_layer(self):
        digest = '%064x' % 77
        edits = dict(
            upper_path=dict(path=LAYERS + digest.upper() + '/diff'),
            short_path=dict(path=LAYERS + digest[:-1] + '/diff'),
            other_store=dict(path='/var/lib/docker/overlay2/' + digest + '/diff'),
            no_diff=dict(path=LAYERS + digest),
            short_link=dict(path=LAYERS + 'l/' + 'A' * 25),
            lower_link=dict(path=LAYERS + 'l/' + 'a' * 26),
            bad_link=dict(path=LAYERS + 'l/' + 'A' * 25 + '1'),
            path_number=dict(path=7),
            resolved_link=dict(resolved=LAYERS + 'l/' + 'A' * 26),
            resolved_other=dict(resolved='/tmp/' + digest + '/diff'),
            resolved_number=dict(resolved=7),
            uid=dict(uid=1), uid_bool=dict(uid=False), uid_text=dict(uid='0'),
            mode=dict(mode='0o755'), mode_number=dict(mode=0o555),
            dev_zero=dict(dev=0), dev_negative=dict(dev=-1), dev_bool=dict(dev=True), dev_text=dict(dev='1'),
            inode_zero=dict(inode=0), inode_bool=dict(inode=True), inode_text=dict(inode='1'))
        for name, change in edits.items():
            with self.subTest(name):
                self.changed('official_layer_identity', lambda p: self.overlay(p)['lowerdirs'][4].update(change))
        self.changed('official_layer_identity', lambda p: self.overlay(p)['lowerdirs'][8].update(
            resolved=self.overlay(p)['lowerdirs'][2]['resolved']))

    def test_the_site_bind_comes_from_the_same_overlay(self):
        edits = dict(not_dict=lambda b: b.clear() or b.update(x=1), extra=lambda b: b.update(options='ro'),
                     missing=lambda b: b.pop('root'), kind=lambda b: b.update(kind='overlay'),
                     target=lambda b: b.update(target=ENGINE + '/official-site'),
                     source=lambda b: b.update(source='/other' + SITE),
                     root=lambda b: b.update(root=SITE + '/'))
        for name, edit in edits.items():
            with self.subTest(name):
                self.changed('official_site_same_overlay_bind', lambda p: edit(self.bind(p)))
        self.changed('official_site_same_overlay_bind', lambda p: p['readonly_mounts'].__setitem__(1, 'bind'))

    def test_one_to_eleven_earlier_state_images(self):
        for rows in ([], [dict(package_sha256='%064x' % (n + 100), bytes=64 * MIB, dev=1, inode=1)
                         for n in range(12)], tuple(self.policy['historical_state_mounts']), {}):
            with self.subTest(rows=type(rows).__name__ + str(len(rows))):
                self.changed('historical_state_mounts_bound', lambda p: p.update(historical_state_mounts=rows))

    def test_each_earlier_image_is_another_package_s_bounded_file(self):
        edits = dict(selected=dict(package_sha256=SELECTED), upper=dict(package_sha256='B' * 64),
                     short=dict(package_sha256='b' * 63), number=dict(package_sha256=7),
                     small=dict(bytes=32 * MIB - 1), large=dict(bytes=256 * MIB + 1), bool_bytes=dict(bytes=True),
                     float_bytes=dict(bytes=64.0 * MIB),
                     dev=dict(dev=0), dev_bool=dict(dev=True), dev_text=dict(dev='1'),
                     inode=dict(inode=0), inode_bool=dict(inode=True), inode_text=dict(inode='1'))
        for name, change in edits.items():
            with self.subTest(name):
                self.changed('historical_state_identity', lambda p: p['historical_state_mounts'][0].update(change))
        for name, edit in dict(extra=lambda m: m.update(path='/x'), missing=lambda m: m.pop('dev'),
                               not_dict=lambda m: m.clear()).items():
            with self.subTest(name):
                self.changed('historical_state_identity', lambda p: edit(p['historical_state_mounts'][0]))
        self.changed('historical_state_identity', lambda p: p['historical_state_mounts'].append(
            dict(p['historical_state_mounts'][0])))
        self.changed('historical_state_identity', lambda p: p['historical_state_mounts'].append('image'))

    def test_the_original_state_image_is_named_by_device_and_inode(self):
        for identity in (dict(dev=0, inode=1), dict(dev=1, inode=0), dict(dev=True, inode=1), dict(dev=1, inode='1'),
                         dict(dev=1), dict(dev=1, inode=1, size=1), [1, 1], dict(dev=-1, inode=1)):
            with self.subTest(identity=identity):
                self.changed('original_state_identity_fields', lambda p: p.update(state_image_identity=identity))


class Documents(unittest.TestCase):
    def refused(self, why, raw):
        with self.assertRaises(ContractError) as caught:
            recovery._parse(raw)
        self.assertEqual(str(caught.exception), 'native_recovery_' + why)

    def test_raw_json_is_bytes_of_at_most_fifty_thousand(self):
        exact = b'"' + b'a' * 49998 + b'"'
        self.assertEqual(recovery._parse(exact), 'a' * 49998)
        self.refused('json_raw_bound', b'"' + b'a' * 49999 + b'"')
        for raw in ('{}', bytearray(b'{}'), None):
            with self.subTest(raw=raw):
                self.refused('json_raw_bound', raw)

    def test_the_canonical_value_is_also_bounded(self):
        def numbers(count, tail=b''):
            return b'[' + b','.join([b'1e9'] * count) + tail + b']'
        # Each 1e9 is encoded as 1000000000.0: thirteen bytes with its comma.
        exact = numbers(3845, b',1e10')
        self.assertEqual(len(recovery.encoded(json.loads(exact))), 50000)
        self.assertEqual(len(recovery._parse(exact)), 3846)
        over = numbers(3845, b',1e11')
        self.assertEqual(len(recovery.encoded(json.loads(over))), 50001)
        self.refused('json_value_bound', over)

    def test_repeated_keys_and_non_finite_numbers_are_refused(self):
        self.refused('duplicate_json_key', b'{"a":1,"b":{"c":1,"c":2}}')
        for raw in (b'[NaN]', b'{"a":Infinity}', b'-Infinity'):
            with self.subTest(raw=raw):
                with self.assertRaises(ContractError) as caught:
                    recovery._parse(raw)
                self.assertEqual(str(caught.exception), 'native_recovery_nonfinite_json')
        self.assertEqual(recovery._parse(b'{"b":1,"a":[1.5,null]}'), {'a': [1.5, None], 'b': 1})


class ImmutableConfiguration(unittest.TestCase):
    def cfg(self, **extra):
        return dict(selected_package_sha256=SELECTED, preflight={'checked': True},
                    limits=dict(state_bytes=64 * MIB, local_preflight_sha256='c' * 64), **extra)

    def test_package_and_limits_without_the_local_preflight(self):
        cfg = self.cfg()
        value = recovery.immutable_configuration(cfg)
        self.assertEqual(value, dict(selected_package_sha256=SELECTED, limits=dict(state_bytes=64 * MIB)))
        self.assertEqual(cfg['limits']['local_preflight_sha256'], 'c' * 64)
        self.assertEqual(recovery.immutable_configuration(self.cfg(recovery_policy={'x': 1})), value)
        without = self.cfg()
        del without['limits']['local_preflight_sha256']
        self.assertEqual(recovery.immutable_configuration(without), value)

    def test_the_configuration_has_exactly_its_fields(self):
        missing = self.cfg()
        del missing['preflight']
        for cfg in (missing, self.cfg(extra=1), self.cfg(recovery_policy={}, extra=1), list(self.cfg().items())):
            with self.subTest(cfg=cfg):
                with self.assertRaises(ContractError) as caught:
                    recovery.immutable_configuration(cfg)
                self.assertEqual(str(caught.exception), 'native_recovery_configuration_fields')


if __name__ == '__main__':
    unittest.main()
