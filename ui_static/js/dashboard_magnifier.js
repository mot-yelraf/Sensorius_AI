const ZOOM = 2;
const MARGIN = 8;
const CURSOR_GAP = 16;
const REFRESH_MS = 125;
const DIALOG = 'dialog, [role="dialog"], .modal, .modal-backdrop, #modal-host';
const TOUCH_CONTROL = 'a, button, input, select, textarea, summary, [role="button"]';

function copyStyles(doc) {
  const base = doc.createElement('base');
  base.href = document.baseURI;
  doc.head.append(base);
  const links = [];
  document.querySelectorAll('style, link[rel~="stylesheet"]').forEach(style => {
    const copy = doc.importNode(style, true);
    doc.head.append(copy);
    if (copy.tagName === 'LINK') links.push(copy);
  });
  return links;
}

function copyDashboard(doc, dashboard, scrollers) {
  doc.documentElement.className = document.documentElement.className;
  doc.documentElement.lang = document.documentElement.lang;
  doc.documentElement.dir = document.documentElement.dir;
  doc.body.className = document.body.className;
  doc.body.style.cssText = document.body.style.cssText;

  const copy = doc.importNode(dashboard, true);
  copy.classList.remove('is-touch-magnifying');
  const selects = dashboard.querySelectorAll('select');
  copy.querySelectorAll('select').forEach((select, index) => {
    select.value = selects[index].value;
  });
  const scrollPairs = [];
  for (const element of scrollers) {
    if (!dashboard.contains(element)) {
      scrollers.delete(element);
      continue;
    }
    const path = [];
    for (let node = element; node !== dashboard; node = node.parentElement) {
      path.unshift(Array.prototype.indexOf.call(node.parentElement.children, node));
    }
    scrollPairs.push([element, path.reduce((parent, index) => parent.children[index], copy)]);
  }
  copy.querySelectorAll('canvas').forEach(canvas => { canvas.style.visibility = 'hidden'; });
  copy.querySelectorAll(`script, style, link, iframe, object, embed, ${DIALOG}`).forEach(element => element.remove());
  let branch = copy;
  for (let parent = dashboard.parentElement; parent !== document.body; parent = parent.parentElement) {
    const wrapper = doc.importNode(parent, false);
    wrapper.append(branch);
    branch = wrapper;
  }
  doc.body.replaceChildren(branch);
  return scrollPairs;
}

function paintCanvases(target, sources, x, y, halfWidth, halfHeight) {
  const dpr = window.devicePixelRatio || 1;
  const width = Math.round(target.clientWidth * dpr);
  const height = Math.round(target.clientHeight * dpr);
  if (target.width !== width) target.width = width;
  if (target.height !== height) target.height = height;
  const context = target.getContext('2d');
  if (!context) return;
  context.setTransform(ZOOM * dpr, 0, 0, ZOOM * dpr, 0, 0);
  context.clearRect(0, 0, 2 * halfWidth, 2 * halfHeight);
  for (const [source, bounds, clips] of sources) {
    if (!source.width || !source.height
        || bounds.right < x - halfWidth || bounds.left > x + halfWidth
        || bounds.bottom < y - halfHeight || bounds.top > y + halfHeight) continue;
    const left = x - halfWidth;
    const top = y - halfHeight;
    context.save();
    for (const clip of clips) {
      context.beginPath();
      context.rect(clip.left - left, clip.top - top, clip.width, clip.height);
      context.clip();
    }
    context.drawImage(source, bounds.left - left, bounds.top - top, bounds.width, bounds.height);
    context.restore();
  }
}

function startMagnifier(dashboard, onHidden) {
  const listeners = new AbortController();
  const { signal } = listeners;
  const lens = document.createElement('div');
  lens.className = 'dashboard-magnifier';
  lens.setAttribute('aria-hidden', 'true');
  lens.inert = true;
  const frame = document.createElement('iframe');
  frame.title = 'Magnified dashboard';
  frame.tabIndex = -1;
  frame.setAttribute('sandbox', 'allow-same-origin');
  frame.srcdoc = '<!doctype html><html><head></head><body></body></html>';
  const chartLayer = document.createElement('canvas');
  lens.append(frame, chartLayer);

  let pointer = null;
  let raf = 0;
  let stylesheets = null;
  let stylesheetDeadline = 0;
  let dirty = true;
  let canvases = [];
  const scrollers = new Set([dashboard, ...dashboard.querySelectorAll('[data-magnifier-scroll]')]);
  let scrollPairs = [];
  let lastRefresh = -Infinity;
  let viewportWidth = 0;
  let viewportHeight = 0;
  let scrollChanged = true;
  let touchId = null;

  function isOnDashboard(element) {
    if (!dashboard.contains(element)) return false;
    const dialog = element.closest(DIALOG);
    return !dialog || dialog === dashboard;
  }

  function paint(now) {
    raf = 0;
    if (!pointer || !stylesheets || (now < stylesheetDeadline && stylesheets.some(link => !link.sheet))) return;
    const { x, y, touch } = pointer;
    const element = document.elementFromPoint(x, y);
    if (!isOnDashboard(element)) {
      lens.classList.remove('is-visible');
      return;
    }

    const width = lens.offsetWidth;
    const height = lens.offsetHeight;
    const halfWidth = lens.clientWidth / (2 * ZOOM);
    const halfHeight = lens.clientHeight / (2 * ZOOM);
    const sampleX = Math.max(halfWidth, Math.min(document.documentElement.clientWidth - halfWidth, x));
    const sampleY = Math.max(halfHeight, Math.min(innerHeight - halfHeight, y));
    if (viewportWidth !== innerWidth || viewportHeight !== innerHeight) {
      viewportWidth = innerWidth;
      viewportHeight = innerHeight;
      frame.style.width = `${viewportWidth}px`;
      frame.style.height = `${viewportHeight}px`;
      lastRefresh = -Infinity;
    }
    const frameWindow = frame.contentWindow;
    if (scrollChanged || now - lastRefresh >= REFRESH_MS) {
      if (dirty) {
        scrollPairs = copyDashboard(frame.contentDocument, dashboard, scrollers);
        dirty = false;
      }
      frameWindow.scrollTo({ left: window.scrollX, top: window.scrollY, behavior: 'instant' });
      for (const [source, mirror] of scrollPairs) {
        mirror.scrollLeft = source.scrollLeft;
        mirror.scrollTop = source.scrollTop;
      }
      const clips = Array.from(scrollers, element => {
        const bounds = element.getBoundingClientRect();
        return [element, {
          left: bounds.left + element.clientLeft,
          top: bounds.top + element.clientTop,
          width: element.clientWidth,
          height: element.clientHeight,
        }];
      });
      canvases = Array.from(dashboard.querySelectorAll('canvas'), canvas => [
        canvas, canvas.getBoundingClientRect(),
        clips.filter(([element]) => element.contains(canvas)).map(([, bounds]) => bounds),
      ])
        .filter(([, bounds]) => bounds.width && bounds.height);
      scrollChanged = false;
      lastRefresh = now;
    }
    paintCanvases(chartLayer, canvases, sampleX, sampleY, halfWidth, halfHeight);

    const gap = touch ? 32 : CURSOR_GAP;
    const left = touch ? Math.min(x - width / 2, innerWidth - width - MARGIN)
      : (x + width + gap + MARGIN <= innerWidth ? x + gap : x - width - gap);
    const top = y + height + gap + MARGIN <= innerHeight ? y + gap : y - height - gap;
    lens.style.transform = `translate(${Math.max(MARGIN, left)}px, ${Math.max(MARGIN, top)}px)`;
    frame.style.transform = `translate(${lens.clientWidth / 2 - sampleX * ZOOM}px, ${lens.clientHeight / 2 - sampleY * ZOOM}px) scale(${ZOOM})`;
    lens.classList.add('is-visible');
  }

  function queuePaint() {
    if (pointer && stylesheets && !raf) raf = requestAnimationFrame(paint);
  }

  function hide() {
    pointer = null;
    lens.classList.remove('is-visible');
  }

  frame.addEventListener('load', () => {
    stylesheets = copyStyles(frame.contentDocument);
    stylesheetDeadline = performance.now() + 1000;
    queuePaint();
  }, { once: true, signal });
  document.body.append(lens);
  dashboard.classList.add('is-touch-magnifying');

  const observer = new MutationObserver(() => { dirty = true; });
  observer.observe(dashboard, { attributes: true, childList: true, characterData: true, subtree: true });
  observer.observe(document.body, { attributes: true, attributeFilter: ['class', 'style'] });
  const visibility = new MutationObserver(() => {
    if (dashboard.closest('[hidden], [aria-hidden="true"]')) onHidden();
  });
  for (let ancestor = dashboard; ancestor; ancestor = ancestor.parentElement) {
    visibility.observe(ancestor, { attributes: true, attributeFilter: ['hidden', 'aria-hidden'] });
  }

  function setPointer(point, touch) {
    pointer = { x: point.clientX, y: point.clientY, touch };
    queuePaint();
  }
  const passive = { passive: true, signal };
  document.addEventListener('touchstart', event => {
    if (touchId !== null || event.touches.length !== 1 || !isOnDashboard(event.target)
        || event.target.closest(TOUCH_CONTROL)) return;
    const touch = event.changedTouches[0];
    touchId = touch.identifier;
    setPointer(touch, true);
  }, passive);
  document.addEventListener('touchmove', event => {
    if (touchId === null) return;
    const touch = Array.from(event.changedTouches).find(point => point.identifier === touchId);
    if (touch) setPointer(touch, true);
  }, passive);
  function finishTouch(event) {
    if (!Array.from(event.changedTouches).some(point => point.identifier === touchId)) return;
    touchId = null;
    if (event.type === 'touchcancel') hide();
  }
  document.addEventListener('touchend', finishTouch, passive);
  document.addEventListener('touchcancel', finishTouch, passive);
  document.addEventListener('pointermove', event => {
    if (event.pointerType !== 'touch') setPointer(event, false);
  }, passive);
  document.documentElement.addEventListener('pointerleave', event => {
    if (event.pointerType !== 'touch') hide();
  }, { signal });
  window.addEventListener('blur', hide, { signal });
  window.addEventListener('resize', queuePaint, { signal });
  window.addEventListener('scroll', event => {
    const target = event.target;
    if (target instanceof Element && dashboard.contains(target) && !scrollers.has(target)) {
      scrollers.add(target);
      dirty = true;
    }
    scrollChanged = true;
    queuePaint();
  }, { passive: true, capture: true, signal });
  const refresh = setInterval(queuePaint, REFRESH_MS);

  return () => {
    listeners.abort();
    observer.disconnect();
    visibility.disconnect();
    clearInterval(refresh);
    cancelAnimationFrame(raf);
    dashboard.classList.remove('is-touch-magnifying');
    lens.remove();
  };
}

let active = null;
function disable() {
  active?.stop();
  active?.button.setAttribute('aria-pressed', 'false');
  active = null;
}
document.querySelectorAll('[data-dashboard-magnifier]').forEach(button => {
  const dashboard = document.querySelector(button.dataset.dashboardMagnifier);
  if (!dashboard) return;
  button.addEventListener('click', () => {
    const wasEnabled = active?.button === button;
    disable();
    if (wasEnabled) return;
    active = { button, stop: startMagnifier(dashboard, disable) };
    button.setAttribute('aria-pressed', 'true');
  });
});
document.addEventListener('keydown', event => {
  if (event.key === 'Escape') disable();
});
