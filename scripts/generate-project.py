#!/usr/bin/env python3
"""Deterministic Xcode project, using only Python's standard library."""
import hashlib
import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
objects = {}


def ident(key):
    return hashlib.sha256(key.encode()).hexdigest()[:24].upper()


def add(key, isa, **fields):
    identifier = ident(key)
    objects[identifier] = dict(isa=isa, **fields)
    return identifier


def config_list(key, settings):
    configs = []
    for name in ['Debug', 'Release']:
        configs.append(add(f'{key}.{name}', 'XCBuildConfiguration', name=name,
                           baseConfigurationReference=ident('config'),
                           buildSettings=dict(settings, SWIFT_OPTIMIZATION_LEVEL='-Onone' if name == 'Debug' else '-O')))
    return add(f'{key}.configs', 'XCConfigurationList', buildConfigurations=configs,
               defaultConfigurationIsVisible=0, defaultConfigurationName='Release')


config = add('config', 'PBXFileReference', lastKnownFileType='text.xcconfig', path='Config/Tray.xcconfig', sourceTree='SOURCE_ROOT')
icons = add('starter.icons', 'PBXFileReference', lastKnownFileType='folder', path='Sources/TrayCore/Resources/StarterIcons', sourceTree='SOURCE_ROOT')
app_icon = add('tray.icon', 'PBXFileReference', lastKnownFileType='image.icns', path='Sources/TrayApp/Resources/Tray.icns', sourceTree='SOURCE_ROOT')
app_information = add('tray.information', 'PBXFileReference', lastKnownFileType='text.json', path='Sources/TrayApp/Resources/app-information.json', sourceTree='SOURCE_ROOT')
shared = sorted(root.glob('Sources/TrayCore/*.swift')) + sorted(root.glob('Sources/TrayShared/*.swift'))
app_files = shared + sorted(root.glob('Sources/TrayApp/*.swift'))
widget_files = shared + sorted(root.glob('Sources/TrayWidget/*.swift'))
all_files = sorted(set(app_files + widget_files))
file_refs = {}
for path in all_files:
    relative = str(path.relative_to(root))
    file_refs[path] = add(relative, 'PBXFileReference', lastKnownFileType='sourcecode.swift', path=relative, sourceTree='SOURCE_ROOT')
config_refs = [config]
for path in sorted(root.glob('Config/*')):
    if path.name in ['Tray.xcconfig', 'Local.xcconfig', 'app-projects.json'] or path.name.endswith('.local.json'):
        continue
    relative = str(path.relative_to(root))
    config_refs.append(add(relative, 'PBXFileReference', lastKnownFileType='text', path=relative, sourceTree='SOURCE_ROOT'))
products = []
for name, extension, product_type in [('Tray', 'app', 'wrapper.application'), ('TrayWidget', 'appex', 'wrapper.app-extension')]:
    products.append(add(f'{name}.product', 'PBXFileReference', explicitFileType=product_type,
                        includeInIndex=0, path=f'{name}.{extension}', sourceTree='BUILT_PRODUCTS_DIR'))
product_group = add('products', 'PBXGroup', children=products, name='Products', sourceTree='<group>')
source_group = add('sources', 'PBXGroup', children=list(file_refs.values()) + [icons, app_icon, app_information], name='Sources', sourceTree='<group>')
config_group = add('configs', 'PBXGroup', children=config_refs, name='Config', sourceTree='<group>')
main_group = add('main', 'PBXGroup', children=[source_group, config_group, product_group], sourceTree='<group>')
targets = []
for name, files in [('Tray', app_files), ('TrayWidget', widget_files)]:
    builds = [add(f'{name}.{path.relative_to(root)}.build', 'PBXBuildFile', fileRef=file_refs[path]) for path in files]
    sources = add(f'{name}.sources', 'PBXSourcesBuildPhase', buildActionMask=2147483647, files=builds, runOnlyForDeploymentPostprocessing=0)
    frameworks = add(f'{name}.frameworks', 'PBXFrameworksBuildPhase', buildActionMask=2147483647, files=[], runOnlyForDeploymentPostprocessing=0)
    icon_build = add(f'{name}.icons.build', 'PBXBuildFile', fileRef=icons)
    resource_builds = [icon_build]
    if name == 'Tray':
        resource_builds.append(add('Tray.app.icon.build', 'PBXBuildFile', fileRef=app_icon))
        resource_builds.append(add('Tray.app.information.build', 'PBXBuildFile', fileRef=app_information))
    resources = add(f'{name}.resources', 'PBXResourcesBuildPhase', buildActionMask=2147483647, files=resource_builds, runOnlyForDeploymentPostprocessing=0)
    settings = dict(PRODUCT_NAME=name, PRODUCT_BUNDLE_IDENTIFIER='local.tray' if name == 'Tray' else 'local.tray.widget',
                    INFOPLIST_FILE='Config/Tray-Info.plist' if name == 'Tray' else 'Config/Widget-Info.plist',
                    CODE_SIGN_ENTITLEMENTS='Config/Tray.entitlements' if name == 'Tray' else 'Config/Widget.entitlements',
                    GENERATE_INFOPLIST_FILE='NO', SDKROOT='macosx', SUPPORTED_PLATFORMS='macosx',
                    LD_RUNPATH_SEARCH_PATHS='$(inherited) @executable_path/../Frameworks @executable_path/../../../../Frameworks')
    phases, dependencies = [sources, frameworks, resources], []
    if name == 'TrayWidget':
        settings.update(APPLICATION_EXTENSION_API_ONLY='YES', SKIP_INSTALL='YES')
    else:
        embed_file = add('widget.embed.file', 'PBXBuildFile', fileRef=products[1], settings={'ATTRIBUTES': ['CodeSignOnCopy', 'RemoveHeadersOnCopy']})
        phases.append(add('widget.embed', 'PBXCopyFilesBuildPhase', buildActionMask=2147483647, dstPath='', dstSubfolderSpec=13,
                          files=[embed_file], name='Embed App Extensions', runOnlyForDeploymentPostprocessing=0))
        proxy = add('widget.proxy', 'PBXContainerItemProxy', containerPortal=ident('project'), proxyType=1,
                    remoteGlobalIDString=ident('TrayWidget.target'), remoteInfo='TrayWidget')
        dependencies.append(add('widget.dependency', 'PBXTargetDependency', target=ident('TrayWidget.target'), targetProxy=proxy))
    targets.append(add(f'{name}.target', 'PBXNativeTarget', buildConfigurationList=config_list(name, settings), buildPhases=phases,
                       buildRules=[], dependencies=dependencies, name=name, productName=name,
                       productReference=ident(f'{name}.product'),
                       productType='com.apple.product-type.application' if name == 'Tray' else 'com.apple.product-type.app-extension'))
project = add('project', 'PBXProject', attributes={'BuildIndependentTargetsInParallel': 'YES', 'LastUpgradeCheck': '1600'},
              buildConfigurationList=config_list('project', {}), compatibilityVersion='Xcode 14.0',
              developmentRegion='en', hasScannedForEncodings=0, knownRegions=['en', 'zh-Hans', 'Base'],
              mainGroup=main_group, productRefGroup=product_group, projectDirPath='', projectRoot='', targets=targets)


def serialize(value, level=0):
    if isinstance(value, dict):
        return '{\n' + ''.join('\t' * (level + 1) + serialize(k) + ' = ' + serialize(v, level + 1) + ';\n' for k, v in value.items()) + '\t' * level + '}'
    if isinstance(value, list):
        return '(\n' + ''.join('\t' * (level + 1) + serialize(v, level + 1) + ',\n' for v in value) + '\t' * level + ')'
    if isinstance(value, int):
        return str(value)
    return json.dumps(value, ensure_ascii=False)


content = '// !$*UTF8*$!\n' + serialize(dict(archiveVersion=1, classes={}, objectVersion=56, objects=objects, rootObject=project)) + '\n'
scheme = f'''<?xml version="1.0" encoding="UTF-8"?>
<Scheme LastUpgradeVersion="1600" version="1.3">
  <BuildAction parallelizeBuildables="YES" buildImplicitDependencies="YES">
    <BuildActionEntries><BuildActionEntry buildForTesting="YES" buildForRunning="YES" buildForProfiling="YES" buildForArchiving="YES" buildForAnalyzing="YES">
      <BuildableReference BuildableIdentifier="primary" BlueprintIdentifier="{ident('Tray.target')}" BuildableName="Tray.app" BlueprintName="Tray" ReferencedContainer="container:Tray.xcodeproj"/>
    </BuildActionEntry></BuildActionEntries>
  </BuildAction>
  <LaunchAction buildConfiguration="Debug" selectedDebuggerIdentifier="Xcode.DebuggerFoundation.Debugger.LLDB" selectedLauncherIdentifier="Xcode.IDEFoundation.Launcher.LLDB" launchStyle="0" useCustomWorkingDirectory="NO" ignoresPersistentStateOnLaunch="NO" debugDocumentVersioning="YES" debugServiceExtension="internal" allowLocationSimulation="YES">
    <BuildableProductRunnable runnableDebuggingMode="0"><BuildableReference BuildableIdentifier="primary" BlueprintIdentifier="{ident('Tray.target')}" BuildableName="Tray.app" BlueprintName="Tray" ReferencedContainer="container:Tray.xcodeproj"/></BuildableProductRunnable>
  </LaunchAction>
  <ProfileAction buildConfiguration="Release" shouldUseLaunchSchemeArgsEnv="YES" savedToolIdentifier="" useCustomWorkingDirectory="NO" debugDocumentVersioning="YES">
    <BuildableProductRunnable runnableDebuggingMode="0"><BuildableReference BuildableIdentifier="primary" BlueprintIdentifier="{ident('Tray.target')}" BuildableName="Tray.app" BlueprintName="Tray" ReferencedContainer="container:Tray.xcodeproj"/></BuildableProductRunnable>
  </ProfileAction>
  <AnalyzeAction buildConfiguration="Debug"/>
  <ArchiveAction buildConfiguration="Release" revealArchiveInOrganizer="YES"/>
</Scheme>
'''
outputs = {root / 'Tray.xcodeproj/project.pbxproj': content,
           root / 'Tray.xcodeproj/xcshareddata/xcschemes/Tray.xcscheme': scheme}
for path, expected in outputs.items():
    if '--check' in sys.argv:
        if not path.exists() or path.read_text() != expected:
            raise SystemExit(f'工程不同步，请运行 python3 scripts/generate-project.py：{path}')
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(expected)
print('Xcode 工程一致。' if '--check' in sys.argv else '已生成 Tray.xcodeproj。')
