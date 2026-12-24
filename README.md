# NextGIS QTiles

[![QGIS Plugin](https://img.shields.io/badge/QGIS-Plugin-green)](https://plugins.qgis.org/plugins/qtiles/)
[![License](https://img.shields.io/badge/license-GPL%20v2%2B-blue.svg)](https://www.gnu.org/licenses/gpl-2.0.en.html)
[![NextGIS](https://img.shields.io/badge/Developed%20by-NextGIS-1f6feb)](https://nextgis.com)
[![Community](https://img.shields.io/badge/Community-Forum-brightgreen)](https://community.nextgis.com)
[![Docs](https://img.shields.io/badge/docs-available-brightgreen)](https://docs.nextgis.com/docs_ngqgis/source/qtiles.html#qtiles)
[![NextGIS Mobile integrated](https://img.shields.io/badge/NextGIS%20Mobile-Integrated-blue.svg)](https://nextgis.com/nextgis-mobile)

**NextGIS QTiles** is a QGIS plugin that generates raster tile pyramids directly from QGIS projects while preserving QGIS styling.

The plugin renders map layers exactly as they appear in QGIS and exports them as raster tiles suitable for web maps, mobile GIS applications, and offline basemaps.

QTiles is widely used for preparing basemaps and tile packages for web mapping frameworks, mobile GIS, and static map deployments.

![NextGIS logo](assets/nextgis_logo_blue.png)

## Table of Contents

- [Features](#features)
- [Why QTiles](#why-qtiles)
- [Installation](#installation)
- [Usage](#usage)
- [Development](#development)
- [Documentation](#documentation)
- [Community](#community)
- [Commercial support](#commercial-support)
- [License](#license)

## Features

![QTiles interface](assets/qtiles_interface.webp)

* Generate raster tiles directly from QGIS projects
* Preserve full QGIS cartographic styling
* Create multi-zoom tile pyramids
* Preview the selected extent and an adaptive tile grid before generation
* Export tiles in several widely used formats
* Generate tiles for web maps, mobile apps, and offline datasets
* Optionally generate a Leaflet or OpenLayers web viewer

QTiles can generate:
* Directory of tiles (XYZ/TMS folder structure)
* MBTiles
* PMTiles
* NextGIS Mobile-ready tilesets

## Why QTiles

When publishing maps on the web or preparing offline basemaps, raster tiles are one of the most widely used formats.

Creating tile pyramids usually requires additional server software or specialized tools. QTiles simplifies this workflow by allowing users to generate tiles directly from a QGIS project.

Key advantages:
* No additional server required
* Tiles reflect the exact cartography defined in QGIS
* Suitable for both online and offline map distribution
* Simple workflow integrated directly into QGIS
* Extended toolset to manage extent

![QTiles extent](assets/qtiles_extent.webp)

* Extended toolset to manage zoom levels

![QTiles extent](assets/qtiles_zoom.webp)

## Installation

The easiest way to install the plugin is through the QGIS Plugin Manager.

1. Open **Plugins → Manage and Install Plugins**
2. Search for **QTiles**
3. Click **Install Plugin**

After installation the plugin will appear in the **Raster** menu and **QTiles** toolbar.

## Usage

1. Prepare and style your map in QGIS
2. Open QTiles
3. Choose the output format and path
4. Select zoom levels
5. Define the map extent
6. Start tile generation

QTiles will render the project and generate the tile pyramid.
The name and output format share the header row; Save to sits below them,
above the Main, Publication, and Advanced Parameters tabs. The export estimate,
progress, and messages share the area above the action buttons.
Clipping is in the Extent group. The Extent and Tile levels headers put the
magnet, grid, and tile-label buttons above their content frames.
DPI and quality remain on the advanced page. The Create tileset action uses
the settings from all tabs.
The dialog suggests a tileset name from the project title, the project filename,
or the name of its only layer, in that order. Otherwise it suggests “Tileset”.
Choose an export format each time you open the dialog.
Double-click the output path field to open the file or folder picker.
The tile format and size depend on the output type:

| Output | Image formats | Tile sizes (px) | Default |
| --- | --- | --- | --- |
| Directory or ZIP | PNG, JPG | 128, 256, 512, 1024, 2048 | PNG, 256 px |
| MBTiles | PNG, JPG | 256, 512 | PNG, 256 px |
| PMTiles | PNG, JPG | 256, 512 | PNG, 512 px |
| NextGIS Mobile | PNG | 256 | PNG, 256 px |
| NextGIS Web | PNG, JPG | 256 | PNG, 256 px |

To publish a **Tileset** resource, select **NextGIS Web** and choose a resource
group. This uses the active Web GIS connection and resource tree in **NextGIS
Connect 4.x**. If Connect is disabled, enable it in the QGIS Plugin Manager.
For Connect 5.0 or later, update QTiles to a compatible version. Local exports
remain available without Connect. QTiles renders
the tiles into a temporary XYZ ZIP and hands it to Connect for upload. In
**Publication**, choose **Web map** to create a map, **WMS service** to create
a service pointing to the tileset, or **TMS service** to copy the tileset's
built-in XYZ URL without creating another resource. For both TMS and WMS,
the result offers separate actions to copy the service URL and open the
tileset preview. With **Add to project** checked, Connect loads the published
tileset as an XYZ layer for **None**, **Web map** and **TMS service**.
For **WMS service**, Connect loads the WMS layer. No local ZIP is kept.

Directory export stores the pyramid in `<tileset>/tiles/{z}/{x}/{y}.<ext>`.
To include a web map, open **Publication → Engine** and select **Leaflet**,
**OpenLayers**, or **None** (the default). Open `<tileset>/index.html` or
publish the whole tile directory, including its `css/` and `js/` folders.
**Map controls** lets you choose zoom buttons, geolocation, a selector for the
exported tile levels, a scale bar, a full-extent button, and a tile opacity
slider. Zoom buttons, the scale bar, full extent, and tile opacity are enabled
by default. Turning off the zoom buttons does not disable mouse-wheel or
gesture zoom. Geolocation needs permission and
a browser context that supports it (usually HTTPS for a published site).
The map shows the **Tileset boundary** by default; you can hide it in the layer
controls. The viewer and boundary work without a server. The optional
OpenStreetMap basemap requires internet access. Both viewers show an
OpenStreetMap credit while the basemap is visible or while visible exported
tiles include a recognized or explicitly credited OpenStreetMap layer.

Every export also saves a WGS 84 GeoJSON polygon with the export settings in
its attributes. For directory output it is saved as `<tileset>/extent.geojson`,
alongside `index.html` when a viewer is enabled. For single-file output it stays
next to the exported file as `<filename>.<extension>.extent.geojson`.
The optional legacy JSON file contains `name`, `format`, `minZoom`, `maxZoom`,
and `bounds`. GeoJSON already provides the same information along with the
actual geometry and additional settings; keep writing the separate JSON only
if an existing consumer expects its schema. The optional `.mapurl` file is a
tile source descriptor for Geopaparazzi and its successor [SMASH][smash-mapurl].
It lists the relative tile path template, zoom range, center, and XYZ/TMS
convention. For a published source in SMASH, replace the relative path with
the server URL. Neither QGIS layer loading nor the HTML map needs it.

[smash-mapurl]: https://smash-smart-mobile-app-for-surveyors-happyness.readthedocs.io/en/latest/map_types.html#mapurls-online-tile-sources

Enable **Add to project** next to the information button to load the finished export as a
raster layer. This option is available only when the installed QGIS providers
can read the selected raster tileset format. For ZIP, the option is unchecked
and disabled: extract the archive before loading its tiles as an XYZ source.
GDAL can read individual archive members via `/vsizip/`, but the native QGIS
XYZ provider does not read tiles through that virtual filesystem.

The export form stays visible but disabled in an empty project. Export requires
at least one valid visible source layer, even when rendering outside layer extents.
Each newly opened dialog selects the current canvas extent inset by 10% on
each side (80% of its width and height), bounded by the canonical XYZ world.
The current-canvas-extent menu action still selects the full canvas extent.
The extent button's main action starts rectangle selection with the left mouse
button, leaving right-clicks to QGIS. The arrow offers other extent sources.
To use a polygon, select one feature in the active polygon layer and choose
**Use selected feature** from the extent menu. The feature is deselected once
its geometry has been accepted. Drag its vertex handles to adjust
the export outline without modifying the source feature. Multipolygons and holes
are supported; a move that makes the geometry invalid is discarded. Only tiles
with positive-area overlap are counted and exported, even without clipping.
With clipping on, the map is masked to the polygon, including its holes. The
GeoJSON and web viewers use the polygon rather than its bounding rectangle.
Drawing restores the previous map tool (or Pan if none was active). When
enabled, the grid updates as you draw or adjust the extent. Escape keeps the
previous extent.
Choose the export zoom interval with the two handles of the native
`QgsRangeSlider` (Z0–Z22), paired with numeric From/To fields below it and a From map
button for each endpoint. Drag between the handles to move the whole interval
without changing its width. Click outside the interval to move the nearest
handle there, or hold the mouse button to keep dragging that handle. The triangle
above the slider shows the current map zoom, with a dashed guide across the track
that does not cover either handle. Hover over a tick to see its level and
approximate scale; dimmed ticks also explain the limits of the visible XYZ layers.
Drag the triangle to change the map scale without changing the export interval;
map navigation moves the marker in return.
The scale labels are aligned to the theme's
slider handle geometry, with small overview/detailed-scale icons at the sides and compass
icons on the map buttons, recolored to the palette at standard and HiDPI sizes.
Ticks and labels outside the zoom range shared by all visible XYZ sources are
dimmed regardless of the selected export interval.
The scale font is smaller than the dialog text. Hover a spin box or slider
handle for the approximate equatorial scale at 96 DPI (not the current local
QGIS scale). The tooltip updates as the value changes and follows a dragged
handle. Controls use the active Qt/QGIS style and palette, not fixed light/dark colors. The
endpoint controls stack in narrow layouts. Selected endpoints are saved
between dialog sessions; equal endpoints select a single zoom level.

Use **Show extent** in the Extent header to hide or show the selected outline
and its editing handles without changing the selection. Hiding the grid
also hides tile position labels; their previous setting is restored when the
grid is shown again. Neither switch changes the tile count or export.
The grid preview requires valid bounds and is unavailable
when the canvas follows a map theme. The export estimate shows the tile count.
Export tiles are counted mathematically using compact, disjoint XYZ index
ranges, independently of preview visibility and density. Per-level counts are
available in the counter tooltip. Export enumerates the same ranges lazily,
without storing all tiles or their geometries. The count is an estimate of
output files, not a guarantee that every tile will be written successfully.
Tiles touching an exact selection boundary are included as before, except on
edges snapped to the tile grid. Tiles that only touch a snapped edge are
excluded from the preview, estimate, and export. Source-layer extent filtering
is unchanged. XYZ/TMS numbering does not change the count.

The preview draws only visible, continuous boundary lines. Each boundary is
drawn once, retaining its coarsest allowed geometry owner; adjacent cells
never draw the same edge twice. All coarser levels down to the selected minimum
Z are displayed. More detailed levels appear while their projected cell size
is at least 20 logical screen pixels (the smaller dimension near the canvas
center), up to the selected maximum Z. A displayed level stays visible until
its cells shrink below 18 px, avoiding flicker around the threshold. At Z5 with
256 px cells and unrestricted export levels, Z0–Z8 are displayed.

Styles follow the current map level rather than absolute Z. The reference
level uses a solid 1.6 px / 90% line. Its style also takes priority on all
inherited coarser boundaries, which belong to the current XYZ grid too; geometry
is not drawn again. Coarser boundary portions outside the selected current-Z
tile coverage are dimmed to 30% opacity, keeping the same width and solid line.
Portions covered by current-Z tiles retain the bright current-level style.
Finer levels use progressively
shorter dashes or dots and lower opacity. Dashed paths continue across cell
boundaries and have a world-anchored
phase. Navigation updates are coalesced for 40 ms; unchanged label ranges and
map-coordinate paths are reused and follow extent changes immediately, before
the deferred visibility update. No full export pyramid is built for visualization.
Label features are updated in place in one private layer. QGIS places the
tile labels in a separate transparent overlay, which keeps its last complete
frame until the next is ready. Turning labels on or off does not change the
canvas layer list or re-render the base map. The private layer is not added
to the project or exported. Grid display is unavailable while the canvas is
bound to a map theme; counting and export remain available.

Labels use the first visible EPSG:3857 XYZ raster in canvas stacking order,
respecting provider resolutions, zoom limits and known tile pixel ratio/DPI
rules. Without an eligible source, the standard 256 px XYZ resolution rule is
used. The dialog explicitly marks the label Z as **estimated**: public PyQGIS
does not expose the actual native request/cache fallback level. If this Z falls
outside export limits, labels are hidden instead of assigning misleading
coordinates from a different level. Only visible cells at this one level create
label polygons. Labels are formed from numeric `z`, `x`, `y` fields; switching
XYZ/TMS changes the row expression to `2^z - 1 - y` without rebuilding ranges.
In EPSG:4326 and other reprojected CRSs, source resolution is estimated through
`QgsRasterProjector`, followed by the provider's nearest native resolution rule.
Consequently, panning at the same angular resolution can legitimately change
the label Z. Grid style and label Z use the same estimated source level,
including source zoom limits and pixel-ratio/DPI rules. EPSG:3857 uses its direct
pixel resolution. Geographic probes crossing world edges, polar limits or
covering at least 180 degrees are limited to a 256-pixel longest side and
rescaled to device resolution, avoiding expensive refinement of invalid or
wrapped control points. These probes retain the original viewport rather than
clipping it into a different resolution calculation. The estimate is not a
measurement of all requests: QGIS can request multiple levels near projection
discontinuities, and a single probe can differ from the rendered source level.
The result is reused while only the selected
export extent changes; viewport/CRS/size/DPR/transform-context changes invalidate
the cache.
The geographic viewport is clipped to the XYZ world before transforming to
Mercator. Crossing
±180° must not turn a narrow visible strip into an almost world-wide range.
Grid boundaries reach the canonical raster world edges at ±180° and
±85.05112878°; wrapped copies outside the canonical world are not generated.

Export uses private XYZ source snapshots with native zoom limits fixed to the
output tile's Z, independently of output pixel size and DPI. Original project
layers and their rendering styles are preserved. If an XYZ source's configured
zoom range does not cover the requested export range, export is rejected before
overwriting the destination instead of silently substituting another level.
Unavailable server tiles can still be missing; matching request Z does not
guarantee server coverage. This lock applies to XYZ raster sources, not arbitrary
WMS/WMTS services.

Export renders adjacent tiles together in metatiles and crops the result into
individual tiles without resizing. This reduces seams and lets symbols and
labels cross tile boundaries within a block. Set **Advanced Parameters →
Metatile size** to choose the maximum number of tiles per side (1–4, default 4).
Blocks are limited to 4096 pixels per side to bound memory use, and only selected
tiles are written. Metatiling does not bypass raster resampling by QGIS.

**Try QGIS Processing for compatible exports** (off by default) lets the
registered `native:tilesxyzdirectory` algorithm render eligible JPEG folder
exports without clipping. QTiles checks the layer order, style requirements,
XYZ zooms and tile ranges before delegating, then verifies the staged files
before publishing them. Other exports keep the QTiles renderer. Both renderers
produce the same auxiliary files; the export GeoJSON records the renderer used.
Like Processing, QTiles uses the PNG encoder's default settings independently
of the JPEG quality setting.

Enable **Clip tiles to extent** to clip preview polygons and remove exported
content outside the selected extent. These areas are transparent in PNG and use
the map background color in JPEG. **Transparent background** controls the PNG
background inside the extent separately.
Tile dimensions, coordinates and tile count remain unchanged. The option is
off by default. **Show tile coordinates** displays XYZ/TMS coordinates on separate
`z: …`, `x: …`, `y: …` lines inside
tiles only when there is enough screen space, using one zoom level at a time
and QGIS label collision avoidance. Labels stay anchored to the centroid of the
whole preview polygon, not the visible fragment, so panning cannot move them
within a tile. Labels whose centers leave the view are not moved back onscreen.
Labels use a left-aligned, 11 px system monospace font and a
75%-opaque white background with 5 px horizontal / 4 px vertical padding and
4 px rounded corners. All grid zoom levels use the NextGIS blue (`#176fc1`);
the extent outline and handles remain orange.
Labels are preview-only. Alternative
naming modes can provide a QGIS expression through
`TileGridRenderer.set_label_expression()` using the numeric `z`, `x`, `y`
fields; tile names can be formed in the expression without a stored string.
The extent outline and its corner/edge handles are lightweight canvas items, not a
map layer. The outline follows the selected extent immediately, independently
of grid updates, and is never included in exported tiles.
Drag any orange handle on the map to resize the
selected rendering extent. The central cross moves the whole extent, retaining
its WGS84 width and height and stopping at world bounds without clipping it.
Corner handles keep the opposite corner fixed;
handles at the middle of each edge change only width or height, keeping the
opposite edge and the other coordinate bounds fixed. Edge handles are elongated
along their edge and rotate with the canvas. Hold **Shift** to move opposite
sides symmetrically around the original WGS84 center (both axes for corner
handles). Shift can be pressed or released during a drag; world bounds limit
both sides together without moving the center. Hold **Ctrl** while resizing to preserve the
original WGS84 width/height ratio. Corners retain the opposite corner; edge
handles retain the opposite edge midpoint and expand the other axis symmetrically.
**Ctrl+Shift** preserves both the ratio and the original center. Modifiers can
be toggled without moving the pointer, and world limits preserve the ratio.
The center cross still translates the whole area with either modifier. In
EPSG:4326, straight grid lines use an exact two-point projection and dash phase.
Other CRSs are checked per line using projected quarter points: segments that
are straight within a 0.2 px probe tolerance use two endpoints; curved segments
are subdivided with a bounded depth. The world-anchor interval for dash phase
is checked separately, so a locally straight segment does not imply a straight
meridian or parallel everywhere. Curved world-anchor lengths retain a bounded
sampling approximation. No EPSG allowlist is needed for this optimization. Resizing also
works in reprojected or rotated canvases. The draft outline follows the pointer immediately;
grid and count previews update during dragging, coalescing pointer changes over
60 ms with a further 40 ms viewport refresh delay. Release commits the final
extent to the dialog; export is disabled while dragging. Escape cancels the
drag. Handles can be dragged with the Pan tool active; other tools and right
clicks keep their normal QGIS behavior. Handles are
hidden during export, drawing a new extent, or when preview is unavailable.
Use the magnet in the **Extent** header to snap the dragged sides to tile
boundaries within 8 screen pixels at the grid level for the current view.
Snapping works even when the grid is hidden, outside the starting extent,
or with clipping enabled. Moving the center cross snaps nearby sides. If the
north and south edges were both snapped, the move preserves the extent's height
in XYZ tile rows rather than degrees of latitude. Shift and Ctrl still constrain
the resize. The magnet is off by default.
Canvas, visible-layer and project extents are bounded to the Web Mercator tile
domain. A canvas spanning more than one world is clipped before conversion to
WGS84, avoiding wrapped longitude bounds at overview scales.

## Development

QTiles targets QGIS 3.32 through 4.x. Development requires Python 3.10+
with PyQGIS, Qt's `rcc` and `lrelease`, and QGIS Desktop on `PATH`.
Set `QGSMITH_DIR` and `PYTEST_QGSMITH_DIR` to the paths of your local
`qgsmith` and [pytest-qgsmith](https://github.com/nextgis/pytest-qgsmith)
checkouts. The `qgsmith` checkout must
support `supports-qt6`, localized Documentation and Video URLs, and compiled
translation catalogs. Run these commands from the repository root on Linux:

```bash
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
uv pip install --group dev -e "$QGSMITH_DIR" "$PYTEST_QGSMITH_DIR"
qgsmith pack
QT_QPA_PLATFORM=offscreen python -m pytest --run-qgis-desktop
```

`qgsmith pack` writes `dist/qtiles-<version>.zip`. It generates `metadata.txt`
from `pyproject.toml` and `CHANGELOG.txt`. To install into a dedicated test
profile, run `qgsmith install --output /path/to/profile/python/plugins`.
The source directory alone lacks generated resources and metadata.

QGIS calls `classFactory` in `qtiles/__init__.py`. `plugin/plugin_factory.py`
registers the desktop component through `platform.qgis.plugin.factory.PluginFactory`.
The host rolls back
partially started services and owns the startup notice until unload. An early
failure importing the factory is handled by `BootstrapFailure`.

The tests use [pytest-qgsmith](https://github.com/nextgis/pytest-qgsmith).
`python -m pytest -m qgis_package` builds and installs a fresh ZIP in a
temporary profile. Add `--run-qgis-desktop` to exercise toolbar actions,
dialogs, viewer resources and plugin reload. `python -m pytest -m qgis_api`
checks settings, layer sources and tile generation with PyQGIS.
Run `python -m pytest tests/tile_grid tests/export/test_output.py` to check
tile ranges, extent movement and output replacement without starting QGIS.

## Documentation

📘 [Qtiles documentation](https://docs.nextgis.com/docs_ngqgis/source/qtiles.html#qtiles)

🎥 [Video](https://www.youtube.com/watch?v=vU4bGCh5khM)

## Community

💬 [Community forum](https://community.nextgis.com)

## Commercial support

Professional support, enterprise GIS solutions, and consulting services are available from the NextGIS team.

🌍 [NextGIS Website](https://nextgis.com)  

✉️ [Contact us](https://nextgis.com/contact/)

## License

This project is licensed under the **GNU General Public License v2 or later (GPL v2+)**.
