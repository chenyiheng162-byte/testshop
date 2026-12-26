"""Test pictures. usage: mkimg.py <dir>"""
import sys
from PIL import Image, ImageDraw
d = sys.argv[1]
colors = ['#2a6f97', '#bc4749', '#6a994e', '#f4a259', '#7b2cbf', '#e5383b']
for n, c in enumerate(colors):
    for suffix, size in (('a.png', (640, 480)), ('b.jpg', (400, 600))):
        im = Image.new('RGB', size, c)
        draw = ImageDraw.Draw(im)
        for i in range(0, size[0], 40):
            draw.line([(i, 0), (i + n * 15, size[1])], fill='white', width=3)
        draw.text((20, 20), f'picture {n} {suffix}', fill='white')
        im.save(f'{d}/p{n}{suffix}')
Image.new('RGB', (256, 256), '#ffba08').save(f'{d}/avatar.png')
