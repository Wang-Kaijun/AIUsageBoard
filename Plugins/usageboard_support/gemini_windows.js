// Count only the dedicated Chrome instance's document windows, including minimized
// windows and other Spaces. Window titles and page contents are unnecessary.
ObjC.import('AppKit');
ObjC.import('CoreGraphics');

function documentWindows(pid) {
    const ref = $.CGWindowListCopyWindowInfo(0, 0);
    if (!ref) throw Error('Window list unavailable');
    const windows = ObjC.castRefToObject(ref);
    let count = 0;
    for (let i = 0; i < windows.count; i++) {
        const window = windows.objectAtIndex(i);
        if (window.objectForKey('kCGWindowOwnerPID').intValue !== pid ||
            window.objectForKey('kCGWindowLayer').intValue !== 0) continue;
        const bounds = window.objectForKey('kCGWindowBounds');
        if (bounds.objectForKey('Width').doubleValue >= 100 &&
            bounds.objectForKey('Height').doubleValue >= 80) count++;
    }
    return count;
}

function run(argv) {
    const [profile, owner, mode] = argv;
    if (!/\/(?:gemini|kimi)\/chrome-data$/.test(profile) || !['new', 'resume', 'state'].includes(mode)) throw Error('Wrong profile or mode');
    const pid = Number(owner.slice(owner.lastIndexOf('-') + 1));
    if (!Number.isInteger(pid) || pid <= 1) throw Error('Invalid owner');
    const app = $.NSRunningApplication.runningApplicationWithProcessIdentifier(pid);
    if (!app || app.isNil()) return 'ended';
    if (ObjC.unwrap(app.executableURL.path) !== '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome') throw Error('Unexpected app');
    const lock = profile + '/SingletonLock';
    const ownsProfile = () => ObjC.unwrap($.NSFileManager.defaultManager.destinationOfSymbolicLinkAtPathError(lock, null)) === owner;
    let lastWindow = Date.now();
    let sawWindow = false;
    while (ownsProfile()) {
        const count = documentWindows(pid);
        if (mode === 'state') return String(count);
        if (count > 0) {
            if (!sawWindow && mode === 'resume') app.activateWithOptions($.NSApplicationActivateIgnoringOtherApps);
            sawWindow = true;
            lastWindow = Date.now();
        } else if (Date.now() - lastWindow >= (mode === 'new' && !sawWindow ? 10000 : 1750)) {
            if (ownsProfile() && documentWindows(pid) === 0 && !app.terminated) {
                // A second invocation may already have requested a normal quit.
                void app.terminate;
            }
            return 'closing';
        }
        delay(0.4);
    }
    return 'ended';
}
