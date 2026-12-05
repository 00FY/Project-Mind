"""Draw a publication-oriented ProjectMind architecture in PDF, SVG and PNG."""
from pathlib import Path
from html import escape
import math
import os

from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.colors import HexColor

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'docs' / 'figures'
PDFOUT = OUT
OUT.mkdir(parents=True, exist_ok=True)
PDFOUT.mkdir(parents=True, exist_ok=True)
FONT_DIR = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts'
if (FONT_DIR / 'arial.ttf').exists() and (FONT_DIR / 'arialbd.ttf').exists():
    pdfmetrics.registerFont(TTFont('Arial', str(FONT_DIR / 'arial.ttf')))
    pdfmetrics.registerFont(TTFont('Arial-Bold', str(FONT_DIR / 'arialbd.ttf')))
    FONT, BOLD_FONT = 'Arial', 'Arial-Bold'
else:
    FONT, BOLD_FONT = 'Helvetica', 'Helvetica-Bold'
W, H = 1440, 1130
SCALE = 518.4 / W  # 7.2 inches: full-width figure for a two-column paper.
PDF = PDFOUT / 'ProjectMind_Architecture_Graphify.pdf'
SVG = OUT / 'ProjectMind_Architecture_Graphify.svg'
c = canvas.Canvas(str(PDF), pagesize=(W * SCALE, H * SCALE))
c.setTitle('ProjectMind system architecture with optional graph integration')
c.setAuthor('ProjectMind Team')
c.scale(SCALE, SCALE)
svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
       '<title>ProjectMind system architecture with optional Graphify integration</title>',
       '<desc>Five layers show inputs, orchestration and code intelligence, memory verification and persisted graphs, retrieval, and storage and outputs. Dashed borders and arrows indicate optional components.</desc>']
INK = '#20272B'
OPT = '#435D66'


def rect(x, y, w, h, fill='#FFFFFF', stroke=INK, dash=False, width=1.8):
    c.setStrokeColor(HexColor(stroke)); c.setFillColor(HexColor(fill))
    c.setLineWidth(width); c.setDash([7, 4] if dash else [])
    c.rect(x, H-y-h, w, h, fill=1, stroke=1)
    ds = ' stroke-dasharray="7 4"' if dash else ''
    svg.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" stroke="{stroke}" stroke-width="{width}"{ds}/>')


def line(points, color=INK, dash=False, width=1.8, arrow=False):
    c.setStrokeColor(HexColor(color)); c.setLineWidth(width)
    c.setDash([7, 4] if dash else [])
    path = c.beginPath(); path.moveTo(points[0][0], H-points[0][1])
    for x, y in points[1:]: path.lineTo(x, H-y)
    c.drawPath(path)
    ds = ' stroke-dasharray="7 4"' if dash else ''
    coords = ' '.join(f'{x},{y}' for x, y in points)
    svg.append(f'<polyline points="{coords}" fill="none" stroke="{color}" stroke-width="{width}"{ds}/>')
    if arrow:
        x, y = points[-1]; px, py = points[-2]
        angle = math.atan2(y-py, x-px)
        a = (x-9*math.cos(angle)+4*math.sin(angle), y-9*math.sin(angle)-4*math.cos(angle))
        b = (x-9*math.cos(angle)-4*math.sin(angle), y-9*math.sin(angle)+4*math.cos(angle))
        c.setFillColor(HexColor(color)); c.setDash([])
        p = c.beginPath(); p.moveTo(x,H-y); p.lineTo(a[0],H-a[1]); p.lineTo(b[0],H-b[1]); p.close()
        c.drawPath(p, fill=1, stroke=0)
        svg.append(f'<polygon points="{x},{y} {a[0]},{a[1]} {b[0]},{b[1]}" fill="{color}"/>')


def text(x, y, value, size=20, bold=False, anchor='middle', color=INK, max_width=None):
    font = BOLD_FONT if bold else FONT
    if max_width:
        assert pdfmetrics.stringWidth(value, font, size) <= max_width, value
    c.setFillColor(HexColor(color)); c.setFont(font, size)
    if anchor == 'middle': c.drawCentredString(x, H-y, value)
    else: c.drawString(x, H-y, value)
    weight = '700' if bold else '400'
    svg.append(f'<text x="{x}" y="{y}" font-family="Arial,Helvetica,sans-serif" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}" fill="{color}">{escape(value)}</text>')


def node(x, y, title, body, optional=False):
    rect(x, y, 350, 145, fill='#F2F6F7' if optional else '#FFFFFF',
         stroke=OPT if optional else INK, dash=optional)
    text(x+175, y+35, title, 23, True, max_width=326)
    # Divider is intentionally short to leave an uncluttered content area.
    line([(x+18,y+49),(x+332,y+49)], '#B9C1C5', width=1)
    for i, item in enumerate(body):
        text(x+175, y+77+i*26, item, 20, max_width=326)


# Background and layer labels. Keep the figure itself free of a large slide title.
rect(0, 0, W, H, fill='#FFFFFF', stroke='#FFFFFF', width=0)
rows = [65, 275, 485, 695, 905]
labels = [
    ('INPUTS AND', 'INTERFACES'),
    ('ANALYSIS AND', 'ORCHESTRATION'),
    ('KNOWLEDGE AND', 'VALIDATION'),
    ('RETRIEVAL AND', 'CONTEXT'),
    ('PERSISTENCE', 'AND OUTPUTS'),
]
for i, (y, label) in enumerate(zip(rows, labels)):
    rect(20, y-18, 1380, 181, fill='#FAFAFA', stroke='#CAD0D3', width=1)
    line([(194,y-18),(194,y+163)], '#CAD0D3', width=1)
    text(34, y+31, f'LAYER {i+1}', 17, True, anchor='start', color='#596268')
    text(34, y+70, label[0], 16.5, True, anchor='start')
    text(34, y+95, label[1], 16.5, True, anchor='start')

# Input bus: sources, user requests and constitution enter orchestration.
line([(395,210),(395,242),(800,242)], width=1.8)
line([(1205,210),(1205,242),(800,242)], width=1.8)
line([(800,210),(800,275)], arrow=True)
text(530,234,'project data',17)
text(1065,234,'project rules',17)

# Orchestrator dispatches work; optional graph paths are dashed throughout.
line([(625,347.5),(570,347.5)], arrow=True)
line([(975,347.5),(1030,347.5)], color=OPT, dash=True, arrow=True)
line([(800,420),(800,485)], arrow=True)
line([(395,420),(395,485)], arrow=True)
line([(480,420),(480,457),(665,457),(665,485)], arrow=True)
text(569,448,'code evidence',17)
line([(570,557.5),(625,557.5)], arrow=True)
line([(1205,420),(1205,485)], color=OPT, dash=True, arrow=True)

# Retrieval uses verified knowledge and fresh graph-derived candidates.
line([(800,630),(800,661),(395,661),(395,695)], arrow=True)
text(592,652,'knowledge and validity',17)
line([(1205,630),(1205,695)], color=OPT, dash=True, arrow=True)
line([(570,767.5),(625,767.5)], arrow=True)
line([(1030,767.5),(975,767.5)], color=OPT, dash=True, arrow=True)

# Persistent memory is written by M2 and read by retrieval.
line([(220,557.5),(205,557.5),(205,977.5),(220,977.5)], arrow=True)
line([(395,905),(395,840)], arrow=True)
text(450,878,'read',17)
line([(800,840),(800,905)], arrow=True)
line([(1205,840),(1205,905)], color=OPT, dash=True, arrow=True)

node(220,65,'Project repository',[
    'Source files and change events',
    'Configured local project root',
])
node(625,65,'Users and interfaces',[
    'Developer / AI coding assistant',
    'CLI and MCP server',
])
node(1030,65,'Project constitution',[
    'Goals, requirements and decisions',
    'Architecture and constraints',
])

node(220,275,'Code intelligence (M1)',[
    'Python parsing and entity index',
    'Dependencies and change analysis',
    'In-memory code snapshots',
])
node(625,275,'Platform integration (M4)',[
    'Project setup and service registry',
    'Index, query and audit workflows',
    'Shared interfaces and routing',
])
node(1030,275,'Graphify adapter (optional)',[
    'Local AST graph extraction',
    'Graph building and clustering',
    'Additional source languages',
], optional=True)

node(220,485,'Memory creation (M2)',[
    'Evidence-backed project knowledge',
    'Fact and decision extraction',
    'Memory evolution and scoring',
])
node(625,485,'Memory verification (M2)',[
    'Evidence checks and lifecycle status',
    'Audit and transition history',
    'Review findings after changes',
])
node(1030,485,'Persistent code graph',[
    'Graph JSON and file-hash manifest',
    'Freshness and project-root checks',
    'Independent of memory validity',
], optional=True)

node(220,695,'Search and retrieval (M3)',[
    'Memory and M1 code candidates',
    'BM25; optional semantic / hybrid',
    'Optional Qdrant adapter',
])
node(625,695,'Context selection (M3)',[
    'Ranking and deduplication',
    'Task warnings and constraints',
    'Token-budgeted assembly',
])
node(1030,695,'Graph exploration',[
    'Node matching and directed paths',
    'Related source-code candidates',
    'Stale graphs excluded',
], optional=True)

node(220,905,'Local SQLite database',[
    'Persistent memory and evidence',
    'Audit and lifecycle history',
    'Separate from graph JSON storage',
])
node(625,905,'Structured project context',[
    'Relevant code and knowledge',
    'Warnings and source references',
    'Returned through CLI / MCP',
])
node(1030,905,'Interactive graph view',[
    'HTML exploration and node labels',
    'Source-aware symbol inspection',
    'Optional browser export',
], optional=True)

# Compact legend, readable in grayscale. No caption is baked into the artwork.
line([(230,1100),(285,1100)], arrow=True)
text(300,1106,'Core data / control flow',18,anchor='start')
line([(680,1100),(735,1100)], color=OPT,dash=True,arrow=True)
text(750,1106,'Optional Graphify branch',18,anchor='start')

c.showPage(); c.save()
SVG.write_text('\n'.join(svg+['</svg>']), encoding='utf-8')
caption = (
    'Figure 1. ProjectMind system architecture with optional graph integration. '
    'The platform orchestrates code intelligence, persistent project memory and '
    'token-budgeted context retrieval through CLI and MCP interfaces. The optional '
    'Graphify branch builds a local AST-derived graph, persists its source-hash '
    'manifest, and supplies fresh graph-derived code candidates and an interactive '
    'HTML view. Graph relationships support exploration and retrieval; memory '
    'validity remains governed by evidence verification. Dashed borders and arrows '
    'indicate the optional graph branch. M1-M4 denote the four team responsibilities.'
)
(OUT/'ProjectMind_Architecture_Caption.txt').write_text(caption+'\n',encoding='utf-8')
print(PDF)
print(SVG)
