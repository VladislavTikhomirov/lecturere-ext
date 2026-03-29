
document.addEventListener('DOMContentLoaded', () => {

    // ---- Scroll-reveal observer (replaces GSAP dependency) ----
    const revealElements = document.querySelectorAll('.reveal');
    if (revealElements.length > 0) {
        const revealObserver = new IntersectionObserver((entries) => {
            entries.forEach((entry, index) => {
                if (entry.isIntersecting) {
                    // Stagger the reveal for sibling elements
                    const delay = entry.target.dataset.delay || 0;
                    setTimeout(() => {
                        entry.target.classList.add('visible');
                    }, delay);
                    revealObserver.unobserve(entry.target);
                }
            });
        }, {
            threshold: 0.1,
            rootMargin: '0px 0px -60px 0px'
        });

        revealElements.forEach((el, i) => {
            // Auto-stagger children within feature grids
            const parent = el.closest('.features-grid');
            if (parent) {
                el.dataset.delay = i * 80;
            }
            revealObserver.observe(el);
        });
    }


    // ---- Horizontal bento scroll ----
    const bentoWrapper = document.querySelector('.bento-scroll-wrapper');

    if (bentoWrapper) {
        // Convert vertical wheel events into horizontal scroll
        bentoWrapper.addEventListener('wheel', (e) => {
            if (Math.abs(e.deltaY) > Math.abs(e.deltaX)) {
                e.preventDefault();
                bentoWrapper.scrollLeft += e.deltaY;
            }
        }, { passive: false });

        // Drag to scroll
        let isDragging = false;
        let startX = 0;
        let scrollStart = 0;

        bentoWrapper.addEventListener('mousedown', (e) => {
            isDragging = true;
            startX = e.pageX;
            scrollStart = bentoWrapper.scrollLeft;
            bentoWrapper.style.cursor = 'grabbing';
        });

        window.addEventListener('mousemove', (e) => {
            if (!isDragging) return;
            const dx = e.pageX - startX;
            bentoWrapper.scrollLeft = scrollStart - dx;
        });

        window.addEventListener('mouseup', () => {
            if (isDragging) {
                isDragging = false;
                bentoWrapper.style.cursor = '';
            }
        });
    }


    // ---- Smooth cursor glow on cards (follows mouse) ----
    document.querySelectorAll('.feature-card, .bento-item').forEach(card => {
        card.addEventListener('mousemove', (e) => {
            const rect = card.getBoundingClientRect();
            const x = e.clientX - rect.left;
            const y = e.clientY - rect.top;
            card.style.setProperty('--mouse-x', `${x}px`);
            card.style.setProperty('--mouse-y', `${y}px`);
            card.style.background = `
                radial-gradient(
                    300px circle at ${x}px ${y}px,
                    rgba(124, 106, 239, 0.06),
                    transparent 60%
                ),
                var(--card-bg)
            `;
        });

        card.addEventListener('mouseleave', () => {
            card.style.background = '';
        });
    });
});
