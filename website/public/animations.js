
document.addEventListener('DOMContentLoaded', () => {
    const bentoContainer = document.querySelector('.bento-container');
    const bentoGrid = document.querySelector('.bento-grid');
    const getStartedPrompt = document.getElementById('get-started-prompt');
    const scrollWrapper = document.querySelector('.bento-scroll-wrapper');

    scrollWrapper.style.height = `${bentoGrid.scrollWidth}px`;

    window.addEventListener('scroll', () => {
        const bentoRect = scrollWrapper.getBoundingClientRect();
        
        if (bentoRect.top <= 0 && bentoRect.bottom >= window.innerHeight) {
            const scrollableWidth = bentoGrid.scrollWidth - window.innerWidth;
            const scrollProgress = -bentoRect.top / (scrollWrapper.scrollHeight - window.innerHeight);
            const translateX = -scrollProgress * scrollableWidth;

            const clampedTranslateX = Math.max(-scrollableWidth, Math.min(0, translateX));

            bentoGrid.style.transform = `translateX(${clampedTranslateX}px)`;
            getStartedPrompt.style.opacity = '1';

        } else {
            getStartedPrompt.style.opacity = '0';
        }
    });
});
