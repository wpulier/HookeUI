#!/bin/bash
# No keys, signing or publisher. Only public distribution artifacts on a fresh hosted runner.
set -euo pipefail
app="/Applications/HookeUI Beta.app"
runtime="$HOME/Library/Application Support/HookeUI Beta/runtime"
[[ "$GITHUB_ACTIONS" == true && "$HOST_TYPE" == github-hosted && "$RUNNER_OS" == macOS ]]
[[ ! -e "$app" && ! -e "$runtime" && ! -e "$HOME/MicroscopeMind-Beta" ]]
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ && "$PREVIOUS" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]
[[ "$REVISION" =~ ^[a-f0-9]{40}$ && "$VERSION" != "$PREVIOUS" ]]
[[ "$SCENARIO" == first || "$SCENARIO" == update ]]
brew install xcodegen
xcodegen generate
build=(xcodebuild -project VerifyBeta.xcodeproj -scheme VerifyBeta -destination 'platform=macOS,arch=arm64' -derivedDataPath "$RUNNER_TEMP/VerifyBeta")
"${build[@]}" build-for-testing -quiet

install_beta() {
  local version="$1" file="HookeUI-Beta-$1.dmg" stage="$RUNNER_TEMP/volume-$1"
  local base="https://github.com/wpulier/hookeui-beta/releases/download/v$1"
  curl --retry 4 --fail -LsS "$base/$file" -o "$file"
  curl --retry 4 --fail -LsS "$base/SHA256SUMS" -o "checksums-$1"
  awk -v f="$file" '$2==f {print $1"  "f}' "checksums-$1" | shasum -a 256 -c -
  codesign --verify --strict "$file"
  hdiutil attach -readonly -nobrowse -mountpoint "$stage" "$file"
  local source="$stage/HookeUI Beta.app"
  codesign --verify --strict --deep "$source"
  codesign -dv --verbose=4 "$source" 2>&1 | grep -Fx 'TeamIdentifier=SY7TABCD5M'
  [[ "$(plutil -extract CFBundleIdentifier raw "$source/Contents/Info.plist")" == org.hookeui.HookeUI.beta ]]
  [[ "$(plutil -extract CFBundleShortVersionString raw "$source/Contents/Info.plist")" == "$version" ]]
  if [[ "$version" == "$VERSION" ]]; then
    [[ "$(plutil -extract identity.revision raw "$source/Contents/Resources/app/packaged.json")" == "$REVISION" ]]
  fi
  if [[ -e "$app" ]]; then mv "$app" "$RUNNER_TEMP/former-bundle"; fi
  ditto "$source" "$app"
  hdiutil detach "$stage"
  codesign --verify --strict --deep "$app"
  spctl --assess --type execute "$app"
}

exercise() {
  printf '%s' "$1" >/private/tmp/hooke-installed-test
  "${build[@]}" test-without-building -resultBundlePath "$1.xcresult" | tee "$1.log"
  if [[ "$1" == previous ]]; then
    awk '$1 == "RecordedPreviousProject" {print $2}' previous.log >/private/tmp/previous-project
    [[ -s /private/tmp/previous-project ]]
  fi
  codesign --verify --strict --deep "$app"
}
if [[ "$SCENARIO" == update ]]; then
  install_beta "$PREVIOUS"
  exercise previous
  [[ -d "$runtime" ]]
fi
install_beta "$VERSION"
exercise "$SCENARIO"

# Keep both markers intact. A same-version relaunch must repair even this case.
for page in "$runtime"/*/apps/studio/dist/index.html; do
  [[ -f "$page" ]]
  printf 'obsolete shell' >"$page"
done
exercise repair
cmp "$runtime"/*/apps/studio/dist/index.html "$app/Contents/Resources/app/apps/studio/dist/index.html"
