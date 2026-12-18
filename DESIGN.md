# RX100 Studio design constitution

## Product and workflow

RX100 Studio is a desktop RAW development workspace. Its primary flow is **import → select → develop → compare → export**. The Project rail is navigation, the preview is the primary surface, the Adjustments rail is contextual, and Looks sit directly below the preview. Export opens a modal because its scope and output format require a deliberate choice. Theme selection lives in the toolbar and persists between launches.

## Design tokens

[design_tokens.py](design_tokens.py) is the executable source of truth. Add a token there and document its purpose here before applying a new visual rule.

| Level | Definitions |
| --- | --- |
| Primitive | Graphite, midnight and umber color ramps with lavender, mint and amber accents. The spacing scale uses 4 px steps from 0 to 40. Radius scale is 0, 4 and 8 px. Shadows are flat for application surfaces and window-manager owned for native windows. |
| Semantic | Viewer, background, panel, elevated control, subtle divider, control border, primary/secondary/muted text, accent/hover/pressed/on-accent, selection, disabled, focus, success, warning and danger. Use the role that matches the element's purpose. |
| Component | Window and rail dimensions, compact breakpoint, 1 px borders, 2 px focus outline, 16 px icon target glyph, toolbar/status/control/row/section/dialog padding and look thumbnail dimensions. Controls derive their height from typography and padding to respect platform scaling. |
| Hierarchy | Backdrop → image → inline feedback → popup → modal. Tk manages draw order and native popup elevation. |
| Motion | State changes are immediate. The preview request debounces rapid changes and polls background work. No decorative motion is used, including in reduced-motion environments. |

Theme selection changes color, never geometry or interaction. Studio is the graphite default. Neon Circuit uses midnight surfaces and mint accents. Darkroom uses umber surfaces and amber accents. Accent identifies a primary action, a selected value or a focus boundary. Both text and an outline distinguish keyboard focus and selection where they coincide.

## Typography

Use the platform UI family and platform fixed-width family. The table shows point size, weight and target line height. Tk uses native font metrics with spacing tokens to approximate leading and has no letter-spacing override. Tracking is zero throughout.

| Role | Size / weight / leading |
| --- | --- |
| Display | 22 / bold / 28 |
| Page title | 17 / bold / 22 |
| Section | 13 / bold / 18 |
| Subsection | 11 / bold / 16 |
| Body large | 13 / regular / 18 |
| Body | 11 / regular / 16 |
| Body small | 10 / regular / 14 |
| Label | 11 / bold / 16 |
| Caption | 10 / regular / 14 |
| Metadata | 10 / fixed-width regular / 14 |
| Mono | 11 / fixed-width regular / 16 |

## Desktop shell

At standard and large sizes, keep both rails aligned to the preview and give surplus width to the image. Below 1050 px, narrow both rails while keeping import, compare, zoom and export accessible. At the 840 × 600 minimum the photo canvas shrinks first. Looks scroll horizontally inside their own region when needed. Project filenames can scroll horizontally within their list. Platform-native windows may enforce a larger practical minimum at high display scaling.

The interface runs on Tk. Its flat controls use square corners and thin borders, with the native window chrome and menus handling their own shape and elevation. Reserve the radius and icon scales for components that implement them. Avoid fake translucency, gradients, decorative icons and nested cards.

## Components and interaction

| Pattern | Behavior and states |
| --- | --- |
| Button and toggle | Shared primary and secondary styles. Use descriptive text, a distinct hover surface, pressed and disabled states, and a visible focus border. A toggle reports selection and updates its action label. Buttons activate with Space or Enter. |
| Select, checkbox and slider | Use native Tk/ttk controls with visible labels, keyboard navigation and focus. Dialog fields use the same styles as workspace fields. An incompatible export format is removed from the available choices. |
| Project navigation | Single-selection list, with native arrow navigation and wheel scrolling. Focus and selected row are visually distinct. Preserve the current photo on canceled import. |
| Look cards | One tab stop for the selected preset. Arrows move the selection, Home/End jump to the ends, and focusing a preset keeps it in view. Thumbnail and text share one control. Text remains available before thumbnails load. |
| Preview | Center the image. Support fit, zoom, pointer drag and keyboard arrow panning when zoomed. Communicate empty, loading and error states in context. |
| Dialog | Single modal with a title, field groups, a primary action and Cancel. Escape closes it and focus returns to the invoking control. File pickers and alerts follow operating-system conventions. |
| Status and feedback | Status stays predictable in the footer. Use plain-language text alongside semantic colors for busy, success and error. Keep long paths and detailed failures in a dialog when necessary. |
| Future components | Icon buttons, search, inputs, radio controls, switches, tabs, tables, popovers, tooltips, notifications, breadcrumbs and context menus inherit shared roles and dimensions when a workflow needs them. Define their keyboard, focus, selected, hover, active, disabled and applicable busy/error states before introducing them. |

Use **⌘O** on macOS or **Ctrl+O** elsewhere to import and **⌘E** or **Ctrl+E** to export. Keep shortcuts scoped to the workspace so they do not activate behind a modal. Tab order follows the toolbar, Project, Preview, Looks and Adjustments. Keep comparisons reversible. Do not overwrite files during export. Use platform file pickers for import rather than presenting unimplemented drag-and-drop. There is no destructive edit history to undo in this workspace.

## Review and change governance

Start with tokens and shared components, then this document and existing conventions. Describe new patterns here before using them on a screen. For each change, check all themes, keyboard focus and selection, the minimum window size, modal cancellation and the empty/loading/error states. Reuse the supported contrast roles and verify readable text on its actual surface. For source builds and platform packages, keep the bundled RAW preview smoke test working.

## LUT editor

LUT_EDITOR_SIZE caps the initial modal size. LUT_RAIL_WIDTH reserves room for grading controls while the preview resizes. LUT_REFRESH_MS coalesces slider changes. The comparison divider marks the boundary between neutral and graded pixels and supports pointer dragging and arrow keys.
