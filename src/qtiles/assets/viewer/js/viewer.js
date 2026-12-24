const osmAttribution = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';
const qtilesAttribution = '<a href="https://github.com/nextgis/qgis_qtiles">NextGIS QTiles</a>';

function exportedTileAttributions(viewer) {
  return viewer.includesOpenStreetMap ? [qtilesAttribution, osmAttribution] : [qtilesAttribution];
}

function installViewerControls(viewer, map) {
  const container = document.getElementById('viewer-controls');
  function add(parent, tag, id, text) {
    const element = document.createElement(tag);
    if (id) element.id = id;
    if (text) element.textContent = text;
    parent.append(element);
    return element;
  }
  const actions = add(container, 'div', 'viewer-actions');
  const layers = add(container, 'details', 'layers');
  layers.open = true;
  add(layers, 'summary', null, viewer.labels.layers);
  function toggle(id, text, callback) {
    const label = add(layers, 'label');
    const input = add(label, 'input', id);
    input.type = 'checkbox';
    input.checked = true;
    input.addEventListener('change', () => callback(input.checked));
    label.append(text);
  }
  toggle('basemap', 'OpenStreetMap', map.showBasemap);
  toggle('tiles', viewer.name, map.showTiles);
  toggle('tileset-boundary', viewer.labels.boundary, map.showBoundary);
  if (viewer.controls.opacity) {
    const opacity = add(layers, 'label', null, viewer.labels.opacity);
    const range = add(opacity, 'input', 'opacity');
    Object.assign(range, {type: 'range', min: 0, max: 1, step: .1, value: 1});
    range.addEventListener('input', () => map.setOpacity(range.valueAsNumber));
  }

  function button(id, text, title, callback) {
    const control = add(actions, 'button', id, text);
    control.type = 'button';
    control.title = title;
    control.setAttribute('aria-label', title);
    control.addEventListener('click', callback);
  }
  if (viewer.controls.zoom) {
    button('zoom-in', '+', viewer.labels.zoomIn, () => map.zoomBy(1));
    button('zoom-out', '−', viewer.labels.zoomOut, () => map.zoomBy(-1));
  }
  if (viewer.controls.location) {
    function failed() { window.alert(viewer.labels.locationError); }
    button('location', viewer.labels.location, viewer.labels.location, () => {
      if (!navigator.geolocation) {
        failed();
        return;
      }
      navigator.geolocation.getCurrentPosition(
        ({coords}) => map.locate(coords.longitude, coords.latitude), failed,
        {timeout: 10000},
      );
    });
  }
  if (viewer.controls.levels) {
    const label = add(actions, 'label', null, viewer.labels.levels);
    const select = add(label, 'select', 'tile-levels');
    for (let z = viewer.minZoom; z <= viewer.maxZoom; z++) {
      add(select, 'option', null, `Z${z}`).value = z;
    }
    function update() {
      select.value = Math.min(viewer.maxZoom, Math.max(viewer.minZoom, Math.round(map.getZoom())));
    }
    select.addEventListener('change', () => map.setZoom(Number(select.value)));
    map.onZoom(update);
    update();
  }
  if (viewer.controls.fit) {
    button('fit-extent', viewer.labels.fit, viewer.labels.fit, map.fit);
  }
}
