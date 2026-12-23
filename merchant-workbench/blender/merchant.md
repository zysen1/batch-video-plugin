# 商品模型与透明转台

在项目根目录运行。实测环境为 Python 3.11 和 Blender 4.5.18 LTS 的 `bpy`。本机已装 Blender 时，可把 `BLENDER` 设为可执行文件路径。使用独立 Python 环境时，可指定 `VELA_PYTHON` 指向已装 `bpy` 的解释器。

```bash
python3 blender/merchant.py --template can --brand NOVA \
  --width 58 --height 148 --color '#F8EAD0' \
  --frames 48 --roll 12 --out ./output/nova

python3 blender/merchant.py --template box --label "./正面.png" \
  --width 90 --depth 45 --height 150 --out ./output/carton
```

- `--template` 可选 `can` 易拉罐、`bottle` 旋盖瓶或 `box` 折叠纸盒。宽、高、厚均用毫米，瓶罐的宽度指直径。
- `--label` 接受本地 PNG 或 JPEG 平面设计图，按比例贴在正面。瓶罐加 `--wrap` 时，图像铺满一整圈，接缝朝后。建议画布宽度取直径 × π，高度取罐高的 85% 或瓶高的 60%。优先使用透明 PNG 标志或平面标签，避免把实物照片贴在模型表面。
- 未提供图片时用 `--brand` 排印品牌。缺少中文字体时可设置 `VELA_FONT` 指向支持中文的字体文件。尺寸与标签控制模板外观，异形产品需单独建模。
- `--size 720` 与 `--samples 8` 是默认渲染尺寸和采样数。初次看效果可用 `--size 320 --samples 3`。默认不渲染转台，`--frames` 可设 2–360，`--roll` 控制转台镜头倾角。

请为 `--out` 选择新目录或空目录。完成后得到可编辑的 `product.blend`、可预览的 `product.glb`、透明的 `front.png`、`angle.png`、`back.png` 和参数记录 `recipe.json`。转台序列由 `frames/0000.png` 开始，一圈不重复首帧。以下命令把 48 帧合成为 2 秒浅色背景的视频。

```bash
ffmpeg -framerate 24 -i ./output/nova/frames/%04d.png \
  -f lavfi -i color=c=0xF5F3EE:s=720x720:r=24 \
  -filter_complex '[1:v][0:v]overlay=shortest=1,format=yuv420p' \
  -c:v libx264 -movflags +faststart ./output/nova/turn.mp4
```

运行 `python3 blender/test_merchant.py` 可在临时目录实测三种建模流程、标签嵌入、透明 PNG、帧导出和输入校验。
