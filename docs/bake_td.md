[<< Return to README](../README.md#documentation)

# Bake TD/UV/Islands to Vertex Color

Bake TD/UV/Islands data to Vertex Color, which can be shown in the 3D Viewport with [Interactive Checker Material](checker_material.md).

# UI Elements and Functionality

![Bake TD Face](./images/ui/bake_texel_face_panel.png)

![Bake TD Island](./images/ui/bake_texel_island_panel.png)

![Bake Islands](./images/ui/bake_islands_panel.png)

![Bake UV Face](./images/ui/bake_uv_panel.png)

![Bake Distortion](./images/ui/bake_distortion_panel.png)

### Bake VC Mode

What data to bake to Vertex Color.

| Value              | Description                                           |
|--------------------|-------------------------------------------------------|
| Texel (by Face)    | Bake Texel Density value for each face                | 
| Texel (by Islands) | Bake Texel Density value for each island              |
| UV Islands         | Bake Visualization of UV Islands (1 island = 1 color) |
| UV Space (%)       | Bake percentage of UV space used by each island       |
| UV Distortion      | Bake UV Distortion value for each island              |

### Auto Min/Max Value (Texel modes only)

Auto calculate min and max value for visualization of Texel Density from selected faces or entire object.

### Min/Max Value (Texel and UV Space modes only)

Set min and max value for visualization of Texel Density or UV Space.

### Island Detect Mode (UV Islands mode only)

How UV islands are grouped for coloring.

| Value      | Description                                                                                   |
|------------|-----------------------------------------------------------------------------------------------|
| By Island  | Each island is colored with a different color                                                  |
| By Match   | Identical UV islands on different selected objects are colored with the same color             |
| By Overlap | Any intersecting UV islands on different selected objects share a color, including overlap chains |

**By Match** compares UV shape, area, and position. Islands with different triangulation can still match, while partial overlaps and contained islands of a different size do not.

**By Overlap** detects any shared UV area. Overlap groups are transitive: if island A overlaps B and B overlaps C, all three islands receive the same color.

Cross-object comparisons preserve the island detection within each object. Colors use a random starting hue and distributed hue steps with full brightness to make consecutive color assignments easier to distinguish.

### Range (UV Distortion mode only)

Set range for visualization of UV Distortion.

### Show Gradient (except UV Islands mode)

Toggle to display a color gradient overlay in the 3D Viewport based on the baked data.

![Bake Gradient](./images/ui/gradient.png)


### Texel Density/UV Islands/UV Space/UV Distortion to VC

Run Bake Texel Density/UV Islands/UV Space/UV Distortion to Vertex Color operator.

### Clear TD Vertex Color

Clear TD Vertex Color only for selected objects.

# Usage Examples

![Bake TD](./images/gifs/bake_td.gif)