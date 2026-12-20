"""Locate side-by-side Slate viewports in one BGRA frame, before cropping either."""

import re


def _toolbars(px, w, h, count):
    # The last few rows of the viewport toolbars are solid. Their outer
    # edges end at a vertical Slate divider, even when the image is black.
    # Only inspect the top part of the editor. Ignore the main toolbar
    # (one continuous strip) and the Outliner (its background continues).
    min_width = max(130, w // 8)
    sample = w // 10
    for y in range(65, min(h - 105, 450, h // 3)):
        pos = y * w + sample
        color = px[pos]
        if not 10 <= color & 255 <= 80 or color & 0xFFFFFF != (color & 255) * 65793:
            continue
        if px[pos - w] != color or px[pos - 2 * w] != color or px[pos + w] == color:
            continue
        if any(px[y * w + x] != color for x in (sample // 2, sample + min_width // 5)):
            continue
        # The application's main toolbar ends in a uniform gray horizontal
        # gutter. A viewport toolbar ends at the image or its black matte.
        below = px[pos + 2 * w] & 0xFFFFFF
        if (
            10 <= below & 255 <= 80
            and below == (below & 255) * 65793
            and all(px[(y + 2) * w + x] & 0xFFFFFF == below for x in range(sample // 2, w // 2, 11))
        ):
            continue
        row = px[y * w : (y + 1) * w].tobytes()
        strips = []
        for match in re.finditer(
            b"(?:" + re.escape(color.to_bytes(4, "little")) + b"){%d,}" % min_width, row
        ):
            a, b = match.start() // 4, match.end() // 4
            if match.start() % 4 or (not strips and a > w // 14):
                break
            if strips and not 2 <= a - strips[-1][1] <= max(40, w // 50):
                break
            probes = range(a + 8, b - 8, max(1, (b - a) // 16))
            if any(px[(y - 2) * w + x] != color for x in probes):
                break
            if sum(px[(y + 2) * w + x] == color for x in probes) > len(probes) // 2:
                break
            # Reject a flat strip at the top/bottom of another widget.
            if not any(px[(y - d) * w + x] != color for d in (10, 15, 20, 25, 30) for x in probes):
                break
            strips.append((a, b))
        if len(strips) == count and strips[-1][1] >= w * 0.48:
            if count == 2:
                left, right = strips
                # Require a real neutral vertical gutter, not a gap in text.
                if not any(
                    10 <= px[y * w + x] & 255 <= 80
                    and px[y * w + x] & 0xFFFFFF == (px[y * w + x] & 255) * 65793
                    and all(px[t * w + x] == px[y * w + x] for t in (y - 9, y + 10, y + 50, y + 100))
                    for x in range(left[1], right[0])
                ):
                    continue
            return y + 1, strips
    raise ValueError("Cannot locate the UE panes. Show the viewport toolbars and press Refresh UE.")


def _image(px, w, h, top, left, right):
    # Only true black letterboxing or a solid slate seam can delimit a
    # scene. Dark streets, unlit surfaces and shadows still belong to it.
    xs = range(left + 6, right - 6, max(1, (right - left) // 68))

    def border(y):
        row = y * w
        color = px[row + xs[0]] & 0xFFFFFF
        if color not in (0, 1) and not (10 <= color & 255 <= 80 and color == (color & 255) * 65793):
            return False
        return all(px[row + x] & 0xFFFFFF == color for x in xs)

    start = None
    for y in range(top, h):
        if border(y):
            if start is not None and y - start >= 100 and (y + 1 == h or border(y + 1)):
                bottom = y
                break
            if start is not None and y - start < 100:
                start = None
        elif start is None:
            start = y
    else:
        raise ValueError("No clear UE image bounds. Restore the editor and press Refresh UE.")
    # Slate may draw a thin black outline, or pillarbox a narrow shot.
    ys = range(start + 4, bottom - 4, max(1, (bottom - start) // 32))

    def black(x):
        return all(px[y * w + x] & 0xFFFFFF == 0 for y in ys)

    a, b = left, right
    while left < right and black(left):
        left += 1
    while left < right and black(right - 1):
        right -= 1
    # A dark wall can touch one edge for its entire height. Only a
    # centered matte (plus a couple of Slate border pixels) is padding.
    if abs((left - a) - (b - right)) > 2:
        pad = min(left - a, b - right)
        left, right = a + pad, b - pad
    if right - left < 100:
        raise ValueError("UE viewport is too narrow. Enlarge it and press Refresh UE.")
    return left, start, right - left, bottom - start


def viewports(core, w, h, pixels, index, count, film=0.0):
    """Return (monitor, other). Never substitute one pane for another."""
    if count not in (1, 2) or not 0 <= index < count or min(w, h) < 180 or len(pixels) != w * h * 4:
        raise ValueError("Use one perspective view or two UE panes side by side.")
    px = memoryview(pixels).cast("I")
    top, strips = _toolbars(px, w, h, count)
    rects = [_image(px, w, h, top, *strip) for strip in strips]
    monitor = rects[index]
    if film and abs(monitor[2] - film * monitor[3]) <= max(6, film * 5):
        monitor = core.gate(monitor, film)
    return monitor, rects[1 - index] if count == 2 else None


def viewport(core, w, h, pixels, index, count):
    return viewports(core, w, h, pixels, index, count)[0]
