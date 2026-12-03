# 品牌图标生成来源

2026-12-03，通过宿主内置 image_gen 工具生成，未调用外部 CLI/API，未使用参考品牌图。

## 原始生成提示词

Use case: logo-brand
Asset type: a single production app icon for an automation task scheduling platform, sidebar and browser favicon.
Primary request: Design an original minimal geometric teal mark suggesting an automatic job flowing through connected steps. One confident continuous rounded angular path folded into a compact upward-moving loop, with one small mint node as its next scheduled step. The shape may subtly evoke an A/J through negative space but must not contain literal text.
Style: flat vector-like filled geometry, crisp edges, generous thick solid strokes and simple bold silhouette, calm professional software identity.
Color palette: deep teal #116B64 dominant, one light mint #7ED6BD accent, no other colors.
Composition: square, single centered icon occupying about 84% of canvas, balanced generous transparent margins. Absolutely transparent background, including outside and inside negative spaces.
Constraints: distinctive original mark; clear at 24 and 32 pixels; only one connected symbol and one node; no small intricate details; no gradients, shadows, 3D, texture, mockup, presentation board, letters, words, frame, border, surrounding tile, watermark, or multiple alternatives.

## 针对性编辑提示词

Edit this exact icon only: preserve the silhouette, geometry, proportions, position and transparent background exactly. Remove ALL gradients, mottling, material noise, glow, shading and texture. Entire teal region must be perfectly uniform solid flat #116B64. Entire mint circular node must be perfectly uniform solid #7ED6BD. Crisp clean antialiased edges. Keep actual alpha transparency outside the icon and in all negative spaces. No other changes, no text, no new objects.

## 产物

- 初次生成：`C:/Users/JIE/.codex/generated_images/01a239c8-0821-74e3-a223-237ff135da11/exec-2d07dcbe-5d97-43f2-80c8-8db268e40ee0.png`。
- 最终编辑：`C:/Users/JIE/.codex/generated_images/01a239c8-0821-74e3-a223-237ff135da11/exec-829b7475-e849-4188-a301-af37baafd1c6.png`。
- 最终图已原样复制到 `apps/frontend/public/brand/autojobs-mark.png`，1254×1254 RGBA，508802 字节，四角透明。
- `favicon-32.png`、`favicon-192.png` 由最终原图使用 Pillow LANCZOS 纯尺寸导出，保留透明通道，没有重绘设计。
- 语义：AJ 负形的圆角流转路径和向上箭头，浅青节点代表下一步任务。首次和编辑后的图均经工具内联查看；编辑产物保留轻微色值变化，未虚构为人工矢量源或保证每个像素严格相同。
