"""Shared artwork for Windows resources, settings and the notification area."""
from PIL import Image, ImageDraw

VERSION = '2.2'
PALETTE = {
    None: ('#10bfa6', '#04505d', '#aefff0'),
    'recording': ('#ff695d', '#b20b40', '#ffe0c2'),
    'processing': ('#609cff', '#4133bd', '#c7eaff'),
}


def icon(mode=None, size=64):
    top, bottom, accent = PALETTE[mode]
    n = 512
    mask = Image.new('L',(n,n))
    ImageDraw.Draw(mask).rounded_rectangle((8,8,503,503),radius=142,fill=255)
    tile = Image.new('RGB',(n,n),top)
    shade = Image.linear_gradient('L').resize((n,n))
    tile.paste(bottom,(0,0,n,n),shade)
    tile.putalpha(mask)
    draw = ImageDraw.Draw(tile)
    # Five rounded strokes form a voice wave. The middle stroke dips like a V.
    for i,(y1,y2) in enumerate(((197,292),(127,338),(207,394),(110,315),(182,266))):
        x = 100 + i*78
        draw.rounded_rectangle((x-25,y1,x+25,y2),radius=25,
                               fill=accent if i in (0,4) else 'white')
    return tile.resize((size,size),Image.Resampling.LANCZOS)
