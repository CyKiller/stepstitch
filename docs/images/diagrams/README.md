# Diagram sources

The diagrams in the main README are drawn from these Mermaid files and committed as SVG, so
they render the same on GitHub, npm and PyPI. To redraw one after editing its `.mmd` file:

```bash
npx -y @mermaid-js/mermaid-cli@11 -i data-flow.mmd -o ../data-flow-light.svg -c theme-light.json -b transparent
npx -y @mermaid-js/mermaid-cli@11 -i data-flow.mmd -o ../data-flow-dark.svg -c theme-dark.json -b transparent
```

Do the same for `fixproof-gate.mmd`. The themes use the website's palette (zinc with an
emerald accent) and plain SVG text, with no HTML labels, so the images display anywhere.
