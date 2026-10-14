BUNDLE_SCHEMA = 'deterministic_RUN_private_resource_bundle_profile_v2'
BUNDLE_MANIFEST_SCHEMA = 'fixed_private_RUN_bundle_manifest_v2'


def contract(value, primary):
    if type(value) is dict and value.get('schema_version') == BUNDLE_SCHEMA:
        need(set(value) == {'schema_version','mission','core_profile','private_bundles','dependencies','source_directory'}, 'bundle_profile_fields')
        core = value['core_profile']
        pins = dict(_core_contract(core, primary))
        need(value['mission']==core['mission'] and value['source_directory']==core['source_directory'], 'bundle_same_core_identity')
        bundles=value['private_bundles']
        need(type(bundles) is list and 1<=len(bundles)<=2,'bundle_count')
        for bundle in bundles:
            need(type(bundle) is dict and set(bundle)=={'manifest','modules'},'bundle_declaration')
            ref=bundle['manifest']
            need(type(ref) is dict and set(ref)=={'path','sha256'} and type(ref['path']) is str and
                 ref['path']=='11_packages/research_supply/private-resource-'+ref['sha256']+'/BUNDLE.json' and
                 type(ref['sha256']) is str and SHA.fullmatch(ref['sha256']), 'bundle_manifest_reference')
            members=bundle['modules']
            need(type(members) is dict and 1<=len(members)<=64,'bundle_module_count')
            for name,pin in members.items():
                need(source_name(name) and type(pin) is str and SHA.fullmatch(pin) and name not in pins,'bundle_module_identity_or_collision')
                pins[name]=pin
        need(len(pins)<=160,'bundle_aggregate_module_count')
        need(len({module_name(n) for n in pins})==len(pins),'bundle_canonical_module_namespace_collision')
        deps=value['dependencies']
        need(type(deps) is dict and set(deps)==set(pins),'bundle_dependency_inventory')
        for name,names in deps.items():
            need(type(names) is list and names==sorted(set(names)) and all(n in pins for n in names),'bundle_uncovered_dependency')
        return pins
    return _core_contract(value, primary)


def bundle_locations(root,value,pins):
    """All bundle sources/assets fixed before any module is installed."""
    if value.get('schema_version')!=BUNDLE_SCHEMA:return {},[]
    import stat
    locations={};assets=[];seen=set();total=0
    for bundle in value['private_bundles']:
        ref=bundle['manifest'];path=root/ref['path']
        need(path.lstat().st_nlink==1,'bundle_manifest_alias')
        raw=read_source(path,ref['sha256']);total+=len(raw)
        manifest=json.loads(raw)
        need(type(manifest) is dict and set(manifest)=={'schema','files'} and
             manifest['schema']==BUNDLE_MANIFEST_SCHEMA,'bundle_manifest_fields')
        rows=manifest['files'];need(type(rows) is list and 1<=len(rows)<=128,'bundle_file_count')
        declared={};base=path.parent
        for row in rows:
            need(type(row) is dict and set(row)=={'path','bytes','sha256','kind'} and
                 type(row['path']) is str and not row['path'].startswith('/') and
                 1<=len(row['path'].split('/'))<=3 and
                 all(re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*',part) and part not in {'.','..'} for part in row['path'].split('/')),
                 'bundle_file_path')
            need(row['kind'] in {'module','asset'} and type(row['bytes']) is int and
                 0<row['bytes']<=MAX_SOURCE and type(row['sha256']) is str and SHA.fullmatch(row['sha256']), 'bundle_file_bound')
            file=base/row['path'];need(file not in seen,'bundle_duplicate_file');seen.add(file)
            st=file.lstat();need(stat.S_ISREG(st.st_mode) and st.st_nlink==1,'bundle_physical_single_object')
            data=read_source(file,row['sha256']);need(len(data)==row['bytes'],'bundle_file_size_changed')
            total+=len(data);need(total<=2*1024*1024,'bundle_total_bytes')
            if row['kind']=='module':
                need(row['path'].startswith('runtime/'),'bundle_module_location')
                name=row['path'][len('runtime/'):]
                need(source_name(name) and name in bundle['modules'] and pins[name]==row['sha256'],'bundle_module_not_declared')
                declared[name]=row['sha256'];locations[name]=file
            else:assets.append((file,row['sha256']))
        need(declared==bundle['modules'],'bundle_missing_module')
        assets.append((path,ref['sha256']))
    return locations,assets
