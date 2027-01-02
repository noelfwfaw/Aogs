"""Apply Aogs native zoom IPC/shortcuts to the shared Alasio webapp only for the duration of a build."""

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


def _patches() -> Iterator[tuple[str, str, str]]:
    """Patch Alasio's Electron shell for clamped native zoom control and iframe sync."""
    yield (
        'shared/ipc.ts',
        'export const IPC_WINDOW_IS_MAXIMIZED = "window:is-maximized";',
        'export const IPC_WINDOW_IS_MAXIMIZED = "window:is-maximized";\n'
        'export const IPC_WINDOW_GET_ZOOM = "window:get-zoom";\n'
        'export const IPC_WINDOW_SET_ZOOM = "window:set-zoom";',
    )
    yield (
        'shared/ipc.ts',
        'export const IPC_WINDOW_MAXIMIZED_CHANGE = "window:maximized-change";',
        'export const IPC_WINDOW_MAXIMIZED_CHANGE = "window:maximized-change";\n'
        'export const IPC_WINDOW_ZOOM_CHANGE = "window:zoom-change";',
    )

    yield (
        'preload/index.ts',
        '  IPC_WINDOW_IS_MAXIMIZED,\n'
        '  IPC_WINDOW_MAXIMIZE,\n'
        '  IPC_WINDOW_MAXIMIZED_CHANGE,',
        '  IPC_WINDOW_GET_ZOOM,\n'
        '  IPC_WINDOW_IS_MAXIMIZED,\n'
        '  IPC_WINDOW_MAXIMIZE,\n'
        '  IPC_WINDOW_MAXIMIZED_CHANGE,\n'
        '  IPC_WINDOW_SET_ZOOM,\n'
        '  IPC_WINDOW_ZOOM_CHANGE,',
    )
    yield (
        'preload/index.ts',
        '  // Fires on every maximize/unmaximize, whatever triggered it.\n'
        '  onWindowMaximizedChange: (callback: (maximized: boolean) => void) => {\n'
        '    const handler = (_: any, maximized: boolean) => callback(maximized);\n'
        '    ipcRenderer.on(IPC_WINDOW_MAXIMIZED_CHANGE, handler);\n'
        '    return () => ipcRenderer.removeListener(IPC_WINDOW_MAXIMIZED_CHANGE, handler);\n'
        '  },',
        '  // Fires on every maximize/unmaximize, whatever triggered it.\n'
        '  onWindowMaximizedChange: (callback: (maximized: boolean) => void) => {\n'
        '    const handler = (_: any, maximized: boolean) => callback(maximized);\n'
        '    ipcRenderer.on(IPC_WINDOW_MAXIMIZED_CHANGE, handler);\n'
        '    return () => ipcRenderer.removeListener(IPC_WINDOW_MAXIMIZED_CHANGE, handler);\n'
        '  },\n'
        '  getZoomFactor: () => ipcRenderer.invoke(IPC_WINDOW_GET_ZOOM) as Promise<number>,\n'
        '  setZoomFactor: (factor: number) => ipcRenderer.invoke(IPC_WINDOW_SET_ZOOM, factor) as Promise<number>,\n'
        '  onZoomFactorChange: (callback: (factor: number) => void) => {\n'
        '    const handler = (_: any, factor: number) => callback(factor);\n'
        '    ipcRenderer.on(IPC_WINDOW_ZOOM_CHANGE, handler);\n'
        '    return () => ipcRenderer.removeListener(IPC_WINDOW_ZOOM_CHANGE, handler);\n'
        '  },',
    )

    yield (
        'main/window.ts',
        '  IPC_WINDOW_IS_MAXIMIZED,\n'
        '  IPC_WINDOW_MAXIMIZE,\n'
        '  IPC_WINDOW_MAXIMIZED_CHANGE,',
        '  IPC_WINDOW_GET_ZOOM,\n'
        '  IPC_WINDOW_IS_MAXIMIZED,\n'
        '  IPC_WINDOW_MAXIMIZE,\n'
        '  IPC_WINDOW_MAXIMIZED_CHANGE,\n'
        '  IPC_WINDOW_SET_ZOOM,\n'
        '  IPC_WINDOW_ZOOM_CHANGE,',
    )
    yield (
        'main/window.ts',
        'const MIN_WINDOW_WIDTH = 480;\n'
        'const MIN_WINDOW_HEIGHT = 480;',
        'const MIN_WINDOW_WIDTH = 480;\n'
        'const MIN_WINDOW_HEIGHT = 480;\n'
        'const ZOOM_MIN = 0.75;\n'
        'const ZOOM_MAX = 1.5;\n'
        'const ZOOM_STEP = 0.05;\n'
        '\n'
        'function clampZoomFactor(factor: number): number {\n'
        '  const clamped = Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, factor));\n'
        '  return Math.round(clamped * 20) / 20;\n'
        '}\n'
        '\n'
        'function applyWindowZoomFactor(win: BrowserWindow, factor: number, notify = true): number {\n'
        '  const next = clampZoomFactor(factor);\n'
        '  if (win.isDestroyed() || win.webContents.isDestroyed()) {\n'
        '    return next;\n'
        '  }\n'
        '  win.webContents.setZoomFactor(next);\n'
        '  if (notify) {\n'
        '    sendToRenderer(IPC_WINDOW_ZOOM_CHANGE, next);\n'
        '  }\n'
        '  return next;\n'
        '}',
    )
    yield (
        'main/window.ts',
        '  win.on("maximize", notifyMaximizedState);\n'
        '  win.on("unmaximize", notifyMaximizedState);',
        '  win.on("maximize", notifyMaximizedState);\n'
        '  win.on("unmaximize", notifyMaximizedState);\n'
        '\n'
        '  win.webContents.on("before-input-event", (event, input) => {\n'
        '    if (input.type !== "keyDown" || !(input.control || input.meta) || input.alt) {\n'
        '      return;\n'
        '    }\n'
        '    const key = input.key;\n'
        '    const code = input.code;\n'
        '    if (key === "+" || key === "=" || code === "Equal" || code === "NumpadAdd") {\n'
        '      event.preventDefault();\n'
        '      applyWindowZoomFactor(win, win.webContents.getZoomFactor() + ZOOM_STEP);\n'
        '    } else if (key === "-" || key === "_" || code === "Minus" || code === "NumpadSubtract") {\n'
        '      event.preventDefault();\n'
        '      applyWindowZoomFactor(win, win.webContents.getZoomFactor() - ZOOM_STEP);\n'
        '    } else if (key === "0" || code === "Numpad0" || (!input.shift && code === "Digit0")) {\n'
        '      event.preventDefault();\n'
        '      applyWindowZoomFactor(win, 1);\n'
        '    }\n'
        '  });\n'
        '\n'
        '  win.webContents.on("zoom-changed", (_event, zoomDirection) => {\n'
        '    const delta = zoomDirection === "in" ? ZOOM_STEP : zoomDirection === "out" ? -ZOOM_STEP : 0;\n'
        '    if (delta !== 0) {\n'
        '      applyWindowZoomFactor(win, win.webContents.getZoomFactor() + delta);\n'
        '    }\n'
        '  });',
    )
    yield (
        'main/window.ts',
        '  ipcMain.handle(IPC_WINDOW_IS_MAXIMIZED, () => getMainWindow()?.isMaximized() ?? false);',
        '  ipcMain.handle(IPC_WINDOW_IS_MAXIMIZED, () => getMainWindow()?.isMaximized() ?? false);\n'
        '\n'
        '  ipcMain.handle(IPC_WINDOW_GET_ZOOM, () => {\n'
        '    const win = getMainWindow();\n'
        '    if (!win || win.webContents.isDestroyed()) return 1;\n'
        '    return clampZoomFactor(win.webContents.getZoomFactor());\n'
        '  });\n'
        '\n'
        '  ipcMain.handle(IPC_WINDOW_SET_ZOOM, (_event, factor: unknown) => {\n'
        '    const win = getMainWindow();\n'
        '    if (!win || win.webContents.isDestroyed()) return 1;\n'
        '    if (typeof factor !== "number" || !Number.isFinite(factor)) {\n'
        '      return clampZoomFactor(win.webContents.getZoomFactor());\n'
        '    }\n'
        '    return applyWindowZoomFactor(win, factor, false);\n'
        '  });',
    )

    yield (
        'renderer/routes/app/+page.svelte',
        '  function sendDownlink() {\n'
        '    const frame = iframe;\n'
        '    if (!frame?.contentWindow) return;\n'
        '    const origin = frontendOrigin;\n'
        '    frame.contentWindow.postMessage(\n'
        '      { type: "alasio:lang", lang: sharedState.displayLang, configLang: sharedState.configLang },\n'
        '      origin,\n'
        '    );\n'
        '    frame.contentWindow.postMessage(\n'
        '      { type: "alasio:theme", theme: sharedState.displayTheme, configTheme: sharedState.configTheme },\n'
        '      origin,\n'
        '    );\n'
        '    frame.contentWindow.postMessage({ type: "alasio:dpi-scaling", dpiScaling: sharedState.dpiScaling }, origin);\n'
        '    frame.contentWindow.postMessage({ type: "alasio:frame", controls: { width: windowFrame.controlsWidth } }, origin);\n'
        '  }',
        '  let zoomReqSeq = 0;\n'
        '\n'
        '  function postZoomState(factor: number, origin: string = frontendOrigin) {\n'
        '    const frame = iframe;\n'
        '    if (!frame?.contentWindow) return;\n'
        '    try {\n'
        '      frame.contentWindow.postMessage({ type: "alasio:zoom-state", factor, supported: true }, origin);\n'
        '    } catch {\n'
        '      // Ignore if the iframe has not navigated to frontendOrigin yet.\n'
        '    }\n'
        '  }\n'
        '\n'
        '  function syncZoomState(origin: string = frontendOrigin) {\n'
        '    const reqSeq = zoomReqSeq;\n'
        '    void window.electronAPI\n'
        '      .getZoomFactor()\n'
        '      .then((factor) => {\n'
        '        if (reqSeq !== zoomReqSeq) return;\n'
        '        postZoomState(factor, origin);\n'
        '      })\n'
        '      .catch(() => {});\n'
        '  }\n'
        '\n'
        '  function sendDownlink() {\n'
        '    const frame = iframe;\n'
        '    if (!frame?.contentWindow) return;\n'
        '    const origin = frontendOrigin;\n'
        '    frame.contentWindow.postMessage(\n'
        '      { type: "alasio:lang", lang: sharedState.displayLang, configLang: sharedState.configLang },\n'
        '      origin,\n'
        '    );\n'
        '    frame.contentWindow.postMessage(\n'
        '      { type: "alasio:theme", theme: sharedState.displayTheme, configTheme: sharedState.configTheme },\n'
        '      origin,\n'
        '    );\n'
        '    frame.contentWindow.postMessage({ type: "alasio:dpi-scaling", dpiScaling: sharedState.dpiScaling }, origin);\n'
        '    frame.contentWindow.postMessage({ type: "alasio:frame", controls: { width: windowFrame.controlsWidth } }, origin);\n'
        '    syncZoomState(origin);\n'
        '  }',
    )
    yield (
        'renderer/routes/app/+page.svelte',
        '      } else if (data.type === "alasio:dpi-scaling" && typeof data.dpiScaling === "boolean") {\n'
        '        window.electronAPI.setDpiScaling(data.dpiScaling);',
        '      } else if (data.type === "alasio:dpi-scaling" && typeof data.dpiScaling === "boolean") {\n'
        '        window.electronAPI.setDpiScaling(data.dpiScaling);\n'
        '      } else if (data.type === "alasio:zoom-probe") {\n'
        '        syncZoomState(event.origin);\n'
        '      } else if (data.type === "alasio:zoom" && typeof data.factor === "number" && Number.isFinite(data.factor)) {\n'
        '        const reqSeq = ++zoomReqSeq;\n'
        '        void window.electronAPI\n'
        '          .setZoomFactor(data.factor)\n'
        '          .then((factor) => {\n'
        '            if (reqSeq !== zoomReqSeq) return;\n'
        '            postZoomState(factor, event.origin);\n'
        '          })\n'
        '          .catch(() => {});',
    )
    yield (
        'renderer/routes/app/+page.svelte',
        '    window.addEventListener("message", listener);\n'
        '    return () => window.removeEventListener("message", listener);',
        '    window.addEventListener("message", listener);\n'
        '    const unsubscribeZoom = window.electronAPI.onZoomFactorChange((factor) => {\n'
        '      zoomReqSeq += 1;\n'
        '      if (!iframeLoaded && !iframeVisible) return;\n'
        '      postZoomState(factor);\n'
        '    });\n'
        '    return () => {\n'
        '      window.removeEventListener("message", listener);\n'
        '      unsubscribeZoom();\n'
        '    };',
    )


@contextmanager
def webapp_branding(alasio_dir: Path) -> Iterator[None]:
    """Restore patched webapp sources byte for byte, including after a failed build."""
    webapp = alasio_dir / 'webapp'
    changes: dict[Path, str] = {}
    for name, old, new in _patches():
        path = webapp / name
        source = changes[path] if path in changes else path.read_text(encoding='utf-8')
        if source.count(old) != 1:
            raise RuntimeError(f'Expected one Aogs webapp patch anchor in {path}: {old!r}')
        changes[path] = source.replace(old, new)

    originals: dict[Path, bytes] = {}
    try:
        for path, source in changes.items():
            originals[path] = path.read_bytes()
            path.write_bytes(source.encode('utf-8'))
        yield
    finally:
        for path, original in originals.items():
            path.write_bytes(original)
