[<< Return to README](../README.md#documentation)

# Select Faces by TD/UV

Select faces by Texel Density or UV Space values in edit mode.

# UI Elements and Functionality

![Select TD Face](./images/ui/select_faces_texel_panel.png)

![Select TD Island](./images/ui/select_islands_texel_panel.png)

![Select UV Island](./images/ui/select_islands_uv_panel.png)

### Select

Select mode for faces or islands.

| Value                 | Description                           |
|-----------------------|---------------------------------------|
| Faces (by Texel)         | Select faces by Texel Density value                    |
| Islands (by Texel)       | Select islands by Texel Density value                  |
| Faces Outside Target TD  | Select faces outside the target Texel Density range    |
| Islands Outside Target TD | Select islands outside the target Texel Density range  |
| Islands (by UV Space)    | Select islands by UV Space percentage                  |

### Select Type (regular TD/UV Space modes only)

Comparison type for selection. Not used in Target TD modes.

| Value        | Description                                |
|--------------|--------------------------------------------|
| Equal To     | Equal to the selected value with threshold | 
| Less Than    | Less than the selected value               |
| Greater Than | Greater than the selected value            |

### Texel / UV Space (regular TD/UV Space modes only)

Value for comparison and selection.

### Target TD and Tolerance (Target TD modes only)

Set the target Texel Density and its allowed deviation in percent. The operator selects only faces or islands outside the resulting range. Both range boundaries are considered valid.

Island Texel Density is averaged by face UV area. The regular **Select Type**, **Select Value**, and **Select Threshold** controls are not used in these modes.

### Select Threshold (Equal To type only)

Threshold for Equal To comparison type.

### Select Faces/Islands By TD/UV Space or Outside Target

Run the selection operator for the current mode. Target TD modes select only outliers below or above the accepted range.

# Usage Examples

![Select TD](./images/gifs/select_td.gif)