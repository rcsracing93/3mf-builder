# Top surfaces

For somebody who wants a nicer or smoother top. Go in this order: a later step cannot repair an earlier one. The builder has no tuned numbers: good values
depend on your printer, nozzle, filament and layer height, and you find them on your own plate.

The build prints one `top:` line when an object has a flat top of 4 cm2 or more and the job says nothing about the top. It is a question, not a warning: only you know if people will see it.

## 1. The flow of the filament (in Studio)

A top with gaps or ridges is often a flow problem. Calibrate it first: Studio, **Calibration** tab > **Flow Rate**, and save the result as a filament preset.
Pattern and ironing do not replace this.

## 2. The pattern

`recipe = "smooth-top"` prints the whole top in one sweep (`globalmonotonicline`). The normal pattern goes region by region and jumps around holes and slots.
In Studio: **Process** > **Strength** > **Top/bottom shells** > **Top surface pattern**.

## 3. Ironing

Ironing goes over the top once more with very little plastic. It takes time, and it shows lines of its own if the values are wrong.

- `recipe = "ironed-top"` irons the last layer of each object (`ironing_type = "topmost"`). In Studio: **Process** > **Quality** > **Ironing**.
- `ironing_type = "top"` irons every top, so each step of a slope or a curved top gets lines too. Use `"topmost"` for those shapes.
- The amount of plastic is `ironing_flow` (percent) times the layer height of the object: a value found at 0.20 mm is not right at 0.12 mm.
- `ironing_direction` is added to the direction of the lines (`infill_direction`).

## The test plate

```toml
printer = "Bambu Lab P1S 0.4 nozzle"
process = "0.20mm Standard @BBL X1C"
[[filament]]
preset = "Bambu PLA Basic @BBL P1S 0.4 nozzle"
color = "#000000"          # a dark color shows faults best
[top_surface_test]
```

Print it, then look in side light. First pick the best tile without ironing, then the best with ironing. Write the values of that tile under `[settings]`
in your jobs, and save them as a process preset in Studio with the filament in its name: Studio keeps ironing in the process, not in the filament.
The lines for each tile are in the summary file next to the 3MF.
