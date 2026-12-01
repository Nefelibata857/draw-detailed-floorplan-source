"""Make one local image for an image-only plan task."""
import argparse
import json
from pathlib import Path

from PIL import Image, ImageOps


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("input",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--crop",nargs=4,type=int,metavar=("LEFT","TOP","RIGHT","BOTTOM"))
    parser.add_argument("--max-side",type=int,default=1400)
    args = parser.parse_args()
    source,target = args.input.resolve(strict=True),args.output.resolve()
    if target.suffix.lower() != ".png" or target == source or target.exists():
        parser.error("Provide a new PNG output path.")
    if not 500 <= args.max_side <= 2400:
        parser.error("--max-side must be between 500 and 2400.")
    with Image.open(source) as original:
        image = ImageOps.exif_transpose(original)
        w,h = image.size
        x0,y0,x1,y1 = args.crop or (0,0,w,h)
        if not (0 <= x0 < x1 <= w and 0 <= y0 < y1 <= h):
            parser.error("Crop must be within the oriented image.")
        if args.crop:
            image = image.crop((x0,y0,x1,y1))
        image.thumbnail((args.max_side,args.max_side),Image.Resampling.LANCZOS)
        image = image.convert("RGB")
        target.parent.mkdir(parents=True,exist_ok=True)
        with target.open("xb") as file:
            image.save(file,format="PNG")
        print(json.dumps({"png":str(target),"crop":[x0,y0,x1,y1],"size":image.size,
                          "pixel_to_source":[(x1-x0)/image.width,(y1-y0)/image.height]},
                         ensure_ascii=True,separators=(",",":")))


if __name__ == "__main__":
    main()
