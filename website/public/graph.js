// ─────────────────────────────────────────────────────────────
// Knowledge Graph Visualization — Canvas-based force-directed
// ─────────────────────────────────────────────────────────────

(function () {
    'use strict';

    // Palette + chrome colours resolved live from tokens.css so the graph
    // automatically re-tints in dark mode and stays in the design system.
    function tokens() {
        const style = getComputedStyle(document.documentElement);
        function v(name, fallback) { return (style.getPropertyValue(name).trim() || fallback); }
        const palette = [];
        for (let i = 1; i <= 10; i++) {
            const c = v('--g' + i, '');
            if (c) palette.push(c);
        }
        if (palette.length === 0) {
            palette.push('#4E7CA8', '#6E9A6B', '#C08457', '#8A5A78', '#4F938C',
                         '#C0A24E', '#C07A7A', '#6B6CA8', '#8A9255', '#A8624C');
        }
        return {
            palette: palette,
            ink: v('--ink', '#232019'),
            paper: v('--paper', '#F7F3EC'),
            borderStrong: v('--border-strong', '#D4C9B5'),
            accent: v('--accent', '#3F6BA3'),
        };
    }
    let TOK = tokens();
    const PALETTE = TOK.palette;
    // Re-read tokens when the theme changes (data-theme mutation).
    new MutationObserver(function () { TOK = tokens(); }).observe(
        document.documentElement, { attributes: true, attributeFilter: ['data-theme'] }
    );

    // ─── DOM refs ───
    const canvas = document.getElementById('graph-canvas');
    const ctx = canvas.getContext('2d');
    const tooltip = document.getElementById('graph-tooltip');
    const loading = document.getElementById('graph-loading');
    const emptyState = document.getElementById('graph-empty');
    const subjectSelect = document.getElementById('graph-subject-select');
    const nodeDetail = document.getElementById('node-detail');
    const detailName = document.getElementById('detail-name');
    const detailMeta = document.getElementById('detail-meta');
    const legendContainer = document.getElementById('community-legend');

    // Stat elements
    const statConcepts = document.getElementById('stat-concepts');
    const statConnections = document.getElementById('stat-connections');
    const statClusters = document.getElementById('stat-clusters');
    const statDocuments = document.getElementById('stat-documents');
    const knowledgeScore = document.getElementById('knowledge-score');

    // ─── State ───
    let nodes = [];
    let edges = [];
    let graphData = null;
    let simulation = null;
    let hoveredNode = null;
    let selectedNode = null;
    let dragNode = null;
    let transform = { x: 0, y: 0, scale: 1 };
    let animating = false;

    // ─── Resize canvas to fill container ───
    function resizeCanvas() {
        const rect = canvas.parentElement.getBoundingClientRect();
        canvas.width = rect.width * devicePixelRatio;
        canvas.height = rect.height * devicePixelRatio;
        canvas.style.width = rect.width + 'px';
        canvas.style.height = rect.height + 'px';
        ctx.setTransform(devicePixelRatio, 0, 0, devicePixelRatio, 0, 0);
    }

    window.addEventListener('resize', () => {
        resizeCanvas();
        draw();
    });

    // ─── Force simulation (lightweight, no d3 dependency) ───
    class ForceSimulation {
        constructor(nodes, edges, width, height) {
            this.nodes = nodes;
            this.edges = edges;
            this.width = width;
            this.height = height;
            this.alpha = 1;
            this.alphaDecay = 0.02;
            this.alphaMin = 0.001;
            this.velocityDecay = 0.4;

            // Initialize positions in a circle
            const cx = width / 2;
            const cy = height / 2;
            const radius = Math.min(width, height) * 0.35;
            nodes.forEach((n, i) => {
                const angle = (2 * Math.PI * i) / nodes.length;
                n.x = cx + radius * Math.cos(angle) + (Math.random() - 0.5) * 20;
                n.y = cy + radius * Math.sin(angle) + (Math.random() - 0.5) * 20;
                n.vx = 0;
                n.vy = 0;
            });

            // Build id-to-index map and adjacency for quick lookup
            this.idxMap = new Map();
            nodes.forEach((n, i) => this.idxMap.set(n.id, i));
            this.adj = new Map();
            nodes.forEach(n => this.adj.set(n.id, new Set()));
            edges.forEach(e => {
                this.adj.get(e.source).add(e.target);
                this.adj.get(e.target).add(e.source);
            });
        }

        tick() {
            if (this.alpha < this.alphaMin) return false;

            const { nodes, edges, width, height, alpha } = this;

            // Center gravity
            const cx = width / 2;
            const cy = height / 2;
            const centerStrength = 0.01 * alpha;
            nodes.forEach(n => {
                n.vx += (cx - n.x) * centerStrength;
                n.vy += (cy - n.y) * centerStrength;
            });

            // Repulsion (Barnes-Hut would be better for large graphs, but this is fine for < 500 nodes)
            const repulseStrength = -200 * alpha;
            for (let i = 0; i < nodes.length; i++) {
                for (let j = i + 1; j < nodes.length; j++) {
                    let dx = nodes[j].x - nodes[i].x;
                    let dy = nodes[j].y - nodes[i].y;
                    let dist = Math.sqrt(dx * dx + dy * dy) || 1;
                    let force = repulseStrength / (dist * dist);
                    let fx = dx / dist * force;
                    let fy = dy / dist * force;
                    nodes[i].vx -= fx;
                    nodes[i].vy -= fy;
                    nodes[j].vx += fx;
                    nodes[j].vy += fy;
                }
            }

            // Attraction (springs along edges)
            const attractStrength = 0.05 * alpha;
            const idealDist = 80;
            const idxMap = this.idxMap;
            edges.forEach(e => {
                const source = nodes[idxMap.get(e.source)];
                const target = nodes[idxMap.get(e.target)];
                if (!source || !target) return;
                let dx = target.x - source.x;
                let dy = target.y - source.y;
                let dist = Math.sqrt(dx * dx + dy * dy) || 1;
                let force = (dist - idealDist) * attractStrength;
                let fx = dx / dist * force;
                let fy = dy / dist * force;
                source.vx += fx;
                source.vy += fy;
                target.vx -= fx;
                target.vy -= fy;
            });

            // Community clustering — same-community nodes attract gently
            const clusterStrength = 0.003 * alpha;
            const communityPositions = new Map();
            nodes.forEach(n => {
                if (!communityPositions.has(n.community)) {
                    communityPositions.set(n.community, { x: 0, y: 0, count: 0 });
                }
                const cp = communityPositions.get(n.community);
                cp.x += n.x;
                cp.y += n.y;
                cp.count++;
            });
            communityPositions.forEach(cp => { cp.x /= cp.count; cp.y /= cp.count; });
            nodes.forEach(n => {
                const cp = communityPositions.get(n.community);
                n.vx += (cp.x - n.x) * clusterStrength;
                n.vy += (cp.y - n.y) * clusterStrength;
            });

            // Apply velocity
            nodes.forEach(n => {
                if (n === dragNode) return;
                n.vx *= (1 - this.velocityDecay);
                n.vy *= (1 - this.velocityDecay);
                n.x += n.vx;
                n.y += n.vy;
            });

            this.alpha *= (1 - this.alphaDecay);
            return true;
        }

        reheat() {
            this.alpha = 0.3;
        }
    }

    // ─── Rendering ───
    function getNodeRadius(node) {
        return Math.max(3, Math.min(16, 3 + Math.sqrt(node.mentions) * 1.5));
    }

    function getNodeColor(node) {
        return PALETTE[node.community % PALETTE.length];
    }

    function draw() {
        const w = canvas.width / devicePixelRatio;
        const h = canvas.height / devicePixelRatio;

        ctx.clearRect(0, 0, w, h);
        ctx.save();
        ctx.translate(transform.x, transform.y);
        ctx.scale(transform.scale, transform.scale);

        // Build quick lookup if simulation exists
        const idxMap = simulation ? simulation.idxMap : null;

        // Edges
        ctx.lineWidth = 0.5 / transform.scale;
        edges.forEach(e => {
            const src = idxMap ? nodes[idxMap.get(e.source)] : nodes.find(n => n.id === e.source);
            const tgt = idxMap ? nodes[idxMap.get(e.target)] : nodes.find(n => n.id === e.target);
            if (!src || !tgt) return;

            const isHighlighted = selectedNode && (src.id === selectedNode.id || tgt.id === selectedNode.id);
            ctx.strokeStyle = isHighlighted ? TOK.accent : TOK.borderStrong;
            ctx.globalAlpha = isHighlighted ? 0.7 : 0.35;
            ctx.lineWidth = isHighlighted ? 1.5 / transform.scale : 0.5 / transform.scale;
            ctx.beginPath();
            ctx.moveTo(src.x, src.y);
            ctx.lineTo(tgt.x, tgt.y);
            ctx.stroke();
        });
        ctx.globalAlpha = 1;

        // Nodes
        nodes.forEach(n => {
            const r = getNodeRadius(n);
            const color = getNodeColor(n);
            const isHovered = hoveredNode && hoveredNode.id === n.id;
            const isSelected = selectedNode && selectedNode.id === n.id;
            const isNeighbor = selectedNode && simulation && simulation.adj.get(selectedNode.id).has(n.id);
            const dimmed = selectedNode && !isSelected && !isNeighbor;

            ctx.beginPath();
            ctx.arc(n.x, n.y, r, 0, Math.PI * 2);
            ctx.fillStyle = dimmed ? TOK.borderStrong : color;
            ctx.globalAlpha = dimmed ? 0.35 : 1;
            ctx.fill();

            if (isHovered || isSelected) {
                ctx.strokeStyle = TOK.paper;
                ctx.lineWidth = 2 / transform.scale;
                ctx.stroke();

                // Subtle halo — matches node hue, keeps intensity in the graph tier
                ctx.shadowColor = color;
                ctx.shadowBlur = 10 / transform.scale;
                ctx.beginPath();
                ctx.arc(n.x, n.y, r, 0, Math.PI * 2);
                ctx.fill();
                ctx.shadowBlur = 0;
            }

            ctx.globalAlpha = 1;

            // Labels for larger or hovered/selected nodes
            if (r > 6 || isHovered || isSelected) {
                const fontSize = Math.max(8, Math.min(12, r * 1.2)) / transform.scale;
                ctx.font = `500 ${fontSize}px "IBM Plex Mono", ui-monospace, monospace`;
                ctx.fillStyle = dimmed ? TOK.borderStrong : TOK.ink;
                ctx.textAlign = 'center';
                ctx.textBaseline = 'top';
                ctx.fillText(n.label, n.x, n.y + r + 3 / transform.scale);
            }
        });

        ctx.restore();
    }

    // ─── Animation loop ───
    function animate() {
        if (!simulation) return;
        const running = simulation.tick();
        draw();
        if (running || dragNode) {
            animating = true;
            requestAnimationFrame(animate);
        } else {
            animating = false;
        }
    }

    function startAnimation() {
        if (!animating) {
            animating = true;
            requestAnimationFrame(animate);
        }
    }

    // ─── Mouse interaction ───
    function canvasToGraph(mx, my) {
        return {
            x: (mx - transform.x) / transform.scale,
            y: (my - transform.y) / transform.scale,
        };
    }

    function findNodeAt(gx, gy) {
        for (let i = nodes.length - 1; i >= 0; i--) {
            const n = nodes[i];
            const r = getNodeRadius(n) + 2;
            const dx = gx - n.x;
            const dy = gy - n.y;
            if (dx * dx + dy * dy <= r * r) return n;
        }
        return null;
    }

    canvas.addEventListener('mousemove', (e) => {
        const rect = canvas.getBoundingClientRect();
        const mx = e.clientX - rect.left;
        const my = e.clientY - rect.top;
        const { x: gx, y: gy } = canvasToGraph(mx, my);

        if (dragNode) {
            dragNode.x = gx;
            dragNode.y = gy;
            dragNode.vx = 0;
            dragNode.vy = 0;
            if (!animating) draw();
            return;
        }

        const node = findNodeAt(gx, gy);
        if (node !== hoveredNode) {
            hoveredNode = node;
            canvas.style.cursor = node ? 'pointer' : 'grab';
            if (node) {
                tooltip.textContent = `${node.label} (${node.mentions} mentions, ${node.degree} connections)`;
                tooltip.style.display = 'block';
                tooltip.style.left = (mx + 12) + 'px';
                tooltip.style.top = (my - 8) + 'px';
            } else {
                tooltip.style.display = 'none';
            }
            if (!animating) draw();
        } else if (node) {
            tooltip.style.left = (mx + 12) + 'px';
            tooltip.style.top = (my - 8) + 'px';
        }
    });

    canvas.addEventListener('mousedown', (e) => {
        const rect = canvas.getBoundingClientRect();
        const mx = e.clientX - rect.left;
        const my = e.clientY - rect.top;
        const { x: gx, y: gy } = canvasToGraph(mx, my);

        const node = findNodeAt(gx, gy);
        if (node) {
            dragNode = node;
            canvas.style.cursor = 'grabbing';
            if (simulation) simulation.reheat();
            startAnimation();
        } else {
            // Pan start
            canvas.dataset.panX = mx;
            canvas.dataset.panY = my;
            canvas.dataset.panning = 'true';
            canvas.style.cursor = 'grabbing';
        }
    });

    canvas.addEventListener('mousemove', (e) => {
        if (canvas.dataset.panning === 'true') {
            const rect = canvas.getBoundingClientRect();
            const mx = e.clientX - rect.left;
            const my = e.clientY - rect.top;
            transform.x += mx - parseFloat(canvas.dataset.panX);
            transform.y += my - parseFloat(canvas.dataset.panY);
            canvas.dataset.panX = mx;
            canvas.dataset.panY = my;
            if (!animating) draw();
        }
    });

    window.addEventListener('mouseup', () => {
        if (dragNode) {
            dragNode = null;
            canvas.style.cursor = hoveredNode ? 'pointer' : 'grab';
        }
        canvas.dataset.panning = 'false';
        canvas.style.cursor = hoveredNode ? 'pointer' : 'grab';
    });

    canvas.addEventListener('click', (e) => {
        const rect = canvas.getBoundingClientRect();
        const mx = e.clientX - rect.left;
        const my = e.clientY - rect.top;
        const { x: gx, y: gy } = canvasToGraph(mx, my);

        const node = findNodeAt(gx, gy);
        selectedNode = node;

        if (node) {
            detailName.textContent = node.label;
            const neighbors = simulation ? [...simulation.adj.get(node.id)].map(id => {
                const n = nodes.find(nn => nn.id === id);
                return n ? n.label : '';
            }).filter(Boolean).slice(0, 10) : [];

            detailMeta.innerHTML = `
                <strong>Community:</strong> ${node.community + 1}<br>
                <strong>Connections:</strong> ${node.degree}<br>
                <strong>Mentions:</strong> ${node.mentions}<br>
                ${neighbors.length ? `<strong>Neighbors:</strong> ${neighbors.join(', ')}` : ''}
            `;
            nodeDetail.classList.add('visible');
        } else {
            nodeDetail.classList.remove('visible');
        }

        if (!animating) draw();
    });

    canvas.addEventListener('wheel', (e) => {
        e.preventDefault();
        const rect = canvas.getBoundingClientRect();
        const mx = e.clientX - rect.left;
        const my = e.clientY - rect.top;

        const zoom = e.deltaY < 0 ? 1.1 : 0.9;
        const newScale = Math.max(0.1, Math.min(5, transform.scale * zoom));

        // Zoom towards cursor
        transform.x = mx - (mx - transform.x) * (newScale / transform.scale);
        transform.y = my - (my - transform.y) * (newScale / transform.scale);
        transform.scale = newScale;

        if (!animating) draw();
    }, { passive: false });

    // ─── Data loading ───
    async function loadSubjects() {
        try {
            const res = await fetch('/api/subjects', { credentials: 'include' });
            if (!res.ok) return;
            const { data } = await res.json();
            subjectSelect.innerHTML = '<option value="">-- Select --</option>';
            data.forEach(s => {
                const opt = document.createElement('option');
                opt.value = s.id;
                opt.textContent = s.name;
                subjectSelect.appendChild(opt);
            });
        } catch (err) {
            console.error('Failed to load subjects:', err);
        }
    }

    async function loadGraph(subjectId) {
        loading.style.display = 'flex';
        emptyState.style.display = 'none';
        selectedNode = null;
        nodeDetail.classList.remove('visible');

        try {
            const res = await fetch(`/api/subjects/${subjectId}/graph`, { credentials: 'include' });
            if (!res.ok) throw new Error('Failed to load graph');
            graphData = await res.json();
        } catch (err) {
            console.error('Graph load error:', err);
            graphData = { nodes: [], edges: [], stats: { concepts: 0, edges: 0, communities: 0, documents: 0, chunks: 0 } };
        }

        loading.style.display = 'none';

        if (!graphData.nodes.length) {
            emptyState.style.display = 'flex';
            nodes = [];
            edges = [];
            simulation = null;
            updateStats({ concepts: 0, edges: 0, communities: 0, documents: 0, chunks: 0 });
            ctx.clearRect(0, 0, canvas.width / devicePixelRatio, canvas.height / devicePixelRatio);
            return;
        }

        emptyState.style.display = 'none';
        nodes = graphData.nodes;
        edges = graphData.edges;

        resizeCanvas();
        const w = canvas.width / devicePixelRatio;
        const h = canvas.height / devicePixelRatio;

        // Reset transform
        transform = { x: 0, y: 0, scale: 1 };

        simulation = new ForceSimulation(nodes, edges, w, h);
        updateStats(graphData.stats);
        buildLegend(graphData.stats.communities);
        startAnimation();
    }

    function updateStats(stats) {
        statConcepts.textContent = stats.concepts;
        statConnections.textContent = stats.edges;
        statClusters.textContent = stats.communities;
        statDocuments.textContent = stats.documents;

        // Knowledge score: weighted formula
        const score = Math.round(
            stats.concepts * 2 +
            stats.edges * 0.5 +
            stats.communities * 10 +
            (stats.documents || 0) * 5
        );
        knowledgeScore.textContent = score;
    }

    function buildLegend(numCommunities) {
        legendContainer.innerHTML = '';
        const count = Math.min(numCommunities, PALETTE.length);
        for (let i = 0; i < count; i++) {
            const item = document.createElement('div');
            item.classList.add('legend-item');
            item.innerHTML = `<span class="legend-dot" style="background:${PALETTE[i]}"></span>Cluster ${i + 1}`;
            legendContainer.appendChild(item);
        }
    }

    // ─── Events ───
    subjectSelect.addEventListener('change', () => {
        const id = subjectSelect.value;
        if (id) {
            loadGraph(id);
        } else {
            nodes = [];
            edges = [];
            simulation = null;
            emptyState.style.display = 'flex';
            ctx.clearRect(0, 0, canvas.width / devicePixelRatio, canvas.height / devicePixelRatio);
            updateStats({ concepts: 0, edges: 0, communities: 0, documents: 0, chunks: 0 });
        }
    });

    // ─── Init ───
    resizeCanvas();
    loadSubjects();

})();
