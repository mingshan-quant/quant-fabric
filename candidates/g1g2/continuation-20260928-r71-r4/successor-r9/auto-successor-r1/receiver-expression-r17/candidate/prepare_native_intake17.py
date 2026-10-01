"""Thin versioned helper: retain native custody/fill/pack and original locks."""
import builtins
import copy
import hashlib
from pathlib import Path
import types

IDENTITY_SHA = '065f91517eb30cae9789442d870fdd196ed5a202ee3a119f0a586bd00930bbb1'
REL = Path('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/receiver-expression-r17/candidate')


def identity(root):
    path = root / REL / 'receiver_identity17.py'
    if path.resolve() != path or not path.is_file() or path.stat().st_size > 1048576:
        raise ValueError('intake17:physical_identity')
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != IDENTITY_SHA:
        raise ValueError('intake17:identity_pin')
    value = types.ModuleType('expression_receiver_identity17')
    value.__file__ = str(path)
    exec(compile(raw, str(path), 'exec', dont_inherit=True), value.__dict__)
    return value


def retained_helper(root):
    i = identity(root)
    old = i.retained(root)
    path = root / i.OLD / 'prepare_native_intake21.py'
    source = old.raw(path, i.HELPER_SHA, 1048576)
    value = types.ModuleType('retained_intake21_explicit_expression_override')
    value.__file__ = __file__
    exec(compile(source, str(path), 'exec', dont_inherit=True), value.__dict__)
    context = {}
    original_skeletons = value.skeletons

    def checked_descriptors(root, descriptors):
        i.require(set(descriptors) == set(i.DESCRIPTORS), 'descriptor_keys')
        h = context['h']
        for key, reference in descriptors.items():
            i.require(h.decode(h.checked_ref(root, reference)) == h.decode(h.checked_ref(
                root, context['scope']['replacement_descriptors'][key])), 'descriptor_semantics:' + key)

    def installed(root, release, release_sha, code_root=None):
        i.require(code_root is None, 'no_staged_fallback')
        result = i.installed(root, release, release_sha)
        context.clear()
        context.update(i.authenticate(root, release, release_sha))
        return result

    def skeletons(f, old_policy, material, registry_sha, floor, descriptors, predecessor):
        i.require(old_policy == context['policy'] and predecessor == context['binding']['policy'],
                  'exact_descriptor_handoff')
        checked_descriptors(root, descriptors)
        result = original_skeletons(f, old_policy, material, registry_sha, floor, descriptors, predecessor)
        # decision.policy shares this same original skeleton, preserving choice reconstruction.
        result['policy']['template'] = copy.deepcopy(context['binding']['successor_template'])
        return result

    def import_checked(name, globals=None, locals=None, fromlist=(), level=0):
        actual = builtins.__import__(name, globals, locals, fromlist, level)
        if name != 'research_material_contract' or level != 0:
            return actual
        facade = types.ModuleType('explicit_prepare_template_binding17')
        facade.__dict__.update(actual.__dict__)

        def verify(root, policy):
            i.require({k: v for k, v in policy.items() if k not in i.DESCRIPTORS}
                      == {k: v for k, v in context['policy'].items() if k not in i.DESCRIPTORS},
                      'prepare_only_current_descriptor_projection')
            checked_descriptors(root, {k: policy[k] for k in i.DESCRIPTORS})
            actual.verify_binding(root, context['policy'])
            i.checked_template(context['h'], root, context['policy'], context['scope'],
                               context['binding']['successor_template'])
        facade.verify_binding = verify
        return facade

    class ConditionalIdentity:
        RELEASE = i.HERE / 'receiver-expression-binding.json'

        def release(self, root, path, pin):
            return i.authenticate(root, path, pin)['binding']

        def engineering(self, binding):
            i.require(binding == context['binding'], 'projection_binding')
            return i.engineering(binding, context['scope'])

    value.installed = installed
    value.skeletons = skeletons
    value.identity21 = lambda root: ConditionalIdentity()
    value.__dict__['__builtins__'] = dict(vars(builtins), __import__=import_checked)
    # Functions created by exec retain the old builtins pointer; set its import hook in place.
    # Use a second pinned exec with the scoped import hook, then rebind the explicit hooks.
    namespace = value.__dict__.copy()
    exec(compile(source, str(path), 'exec', dont_inherit=True), namespace)
    namespace.update(installed=installed, skeletons=skeletons,
                     identity21=lambda root: ConditionalIdentity())
    value.__dict__.update(namespace)
    return value


def runtime():
    root = Path(__file__)
    for _ in (REL / 'prepare_native_intake17.py').parts:
        root = root.parent
    if root / REL / 'prepare_native_intake17.py' != Path(__file__) or root.resolve() != root:
        raise ValueError('intake17:physical_versioned_entry')
    return retained_helper(root)


def prepare(*args, **kwargs):
    return runtime().prepare(*args, **kwargs)


def pack(*args, **kwargs):
    return runtime().pack(*args, **kwargs)


def installed(*args, **kwargs):
    return runtime().installed(*args, **kwargs)


def current(root, f, intake):
    helper = runtime()
    helper.installed(root, Path(intake['release']['path']), intake['release']['sha256'])
    helper.current(root, f, intake)


if __name__ == '__main__':
    runtime().main()
