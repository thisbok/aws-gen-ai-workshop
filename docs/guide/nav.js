/**
 * Shared navigation sidebar for all guide pages.
 * Include via: <script src="nav.js"></script> at end of body.
 * Requires: Lucide icons loaded, Tailwind CSS loaded.
 */

const NAV_HTML = `
<aside id="shared-sidebar" class="w-56 bg-white border-r shrink-0 text-xs hidden md:block" style="position:sticky;top:48px;height:calc(100vh - 48px);overflow-y:auto;">
<nav class="py-3 space-y-0.5">
  <a href="index.html" class="nav-link flex items-center gap-2"><i data-lucide="home" class="w-4 h-4 text-slate-400"></i><span data-lang="en">Start Here</span><span data-lang="ko">시작하기</span></a>

  <div class="pt-3 pb-1 px-4 text-[10px] font-bold text-slate-400 uppercase tracking-wider"><span data-lang="en">Learn</span><span data-lang="ko">학습</span></div>

  <div class="nav-group">
    <a href="architecture.html" class="nav-link nav-group-toggle flex items-center gap-2" onclick="toggleSubMenu(event, this)"><i data-lucide="layout-dashboard" class="w-4 h-4 text-blue-400"></i><span data-lang="en">Architecture</span><span data-lang="ko">아키텍처</span><span class="nav-arrow ml-auto">▸</span></a>
    <div class="nav-group-sub">
      <a href="architecture.html#auth" class="nav-link sub"><span data-lang="en">Authentication Flows</span><span data-lang="ko">인증 흐름</span></a>
      <a href="architecture.html#ssm" class="nav-link sub"><span data-lang="en">SSM & Secrets Map</span><span data-lang="ko">SSM & 시크릿 맵</span></a>
      <a href="architecture.html#pipeline" class="nav-link sub"><span data-lang="en">Embedding Pipeline</span><span data-lang="ko">임베딩 파이프라인</span></a>
    </div>
  </div>

  <div class="pt-3 pb-1 px-4 text-[10px] font-bold text-slate-400 uppercase tracking-wider"><span data-lang="en">Deploy</span><span data-lang="ko">배포</span></div>

  <div class="nav-group">
    <a href="prerequisites.html" class="nav-link nav-group-toggle flex items-center gap-2" onclick="toggleSubMenu(event, this)"><i data-lucide="settings" class="w-4 h-4 text-green-400"></i><span data-lang="en">Prerequisites</span><span data-lang="ko">사전 준비</span><span class="nav-arrow ml-auto">▸</span></a>
    <div class="nav-group-sub">
      <a href="prerequisites.html#win" class="nav-link sub">Windows</a>
      <a href="prerequisites.html#mac" class="nav-link sub">macOS</a>
      <a href="prerequisites.html#linux" class="nav-link sub">Linux</a>
    </div>
  </div>

  <div class="nav-group">
    <a href="deploy.html" class="nav-link nav-group-toggle flex items-center gap-2" onclick="toggleSubMenu(event, this)"><i data-lucide="rocket" class="w-4 h-4 text-orange-400"></i><span data-lang="en">Deploy</span><span data-lang="ko">배포하기</span><span class="nav-arrow ml-auto">▸</span></a>
    <div class="nav-group-sub">
      <a href="deploy.html#features" class="nav-link sub"><span data-lang="en">Feature Flags</span><span data-lang="ko">피처 플래그</span></a>
      <a href="deploy.html#verify" class="nav-link sub"><span data-lang="en">Verify & Test</span><span data-lang="ko">검증 & 테스트</span></a>
      <a href="deploy.html#destroy" class="nav-link sub"><span data-lang="en">Destroy</span><span data-lang="ko">삭제</span></a>
    </div>
  </div>

  <div class="pt-3 pb-1 px-4 text-[10px] font-bold text-slate-400 uppercase tracking-wider"><span data-lang="en">Extend</span><span data-lang="ko">확장</span></div>

  <div class="nav-group">
    <a href="customize.html" class="nav-link nav-group-toggle flex items-center gap-2" onclick="toggleSubMenu(event, this)"><i data-lucide="puzzle" class="w-4 h-4 text-purple-400"></i><span data-lang="en">Customization</span><span data-lang="ko">커스터마이징</span><span class="nav-arrow ml-auto">▸</span></a>
    <div class="nav-group-sub">
      <a href="customize.html#add-mcp" class="nav-link sub"><span data-lang="en">Add MCP Server</span><span data-lang="ko">MCP 서버 추가</span></a>
      <a href="customize.html#add-agent" class="nav-link sub"><span data-lang="en">Add Agent</span><span data-lang="ko">Agent 추가</span></a>
      <a href="customize.html#naming" class="nav-link sub"><span data-lang="en">Naming Rules</span><span data-lang="ko">네이밍 규칙</span></a>
      <a href="customize.html#mistakes" class="nav-link sub"><span data-lang="en">Common Mistakes</span><span data-lang="ko">흔한 실수</span></a>
      <a href="customize.html#samples" class="nav-link sub"><span data-lang="en">Sample Code</span><span data-lang="ko">샘플 코드</span></a>
    </div>
  </div>

  <div class="pt-3 pb-1 px-4 text-[10px] font-bold text-slate-400 uppercase tracking-wider"><span data-lang="en">Help</span><span data-lang="ko">도움</span></div>

  <div class="nav-group">
    <a href="troubleshooting.html" class="nav-link nav-group-toggle flex items-center gap-2" onclick="toggleSubMenu(event, this)"><i data-lucide="life-buoy" class="w-4 h-4 text-red-400"></i><span data-lang="en">Troubleshooting</span><span data-lang="ko">문제 해결</span><span class="nav-arrow ml-auto">▸</span></a>
    <div class="nav-group-sub">
      <a href="troubleshooting.html#logs" class="nav-link sub"><span data-lang="en">Logs & Debug</span><span data-lang="ko">로그 & 디버깅</span></a>
    </div>
  </div>
</nav>
</aside>
`;

function injectNav() {
  // Find or create the flex container
  const main = document.querySelector('main');
  if (!main) return;

  // Wrap existing content in a flex container with sidebar
  const wrapper = document.createElement('div');
  wrapper.className = 'flex';
  wrapper.innerHTML = NAV_HTML;

  const contentWrapper = document.createElement('div');
  contentWrapper.className = 'flex-1 min-w-0';

  // Move main's content into contentWrapper
  while (main.firstChild) {
    contentWrapper.appendChild(main.firstChild);
  }

  // Reassemble: main > flex > [sidebar + content]
  main.className = 'max-w-full';
  main.style.padding = '0';
  wrapper.appendChild(contentWrapper);
  main.appendChild(wrapper);

  // Style content area
  contentWrapper.style.padding = '2rem';
  contentWrapper.style.maxWidth = '800px';

  // Highlight current page and auto-expand its submenu
  const currentPath = window.location.pathname.split('/').pop() || 'index.html';
  document.querySelectorAll('#shared-sidebar .nav-link').forEach(link => {
    const href = link.getAttribute('href') || '';
    const hrefPage = href.split('#')[0];
    if (hrefPage === currentPath || (currentPath === '' && hrefPage === 'index.html')) {
      link.classList.add('active');
      // Auto-expand parent submenu
      const group = link.closest('.nav-group');
      if (group) {
        const sub = group.querySelector('.nav-group-sub');
        const toggle = group.querySelector('.nav-group-toggle');
        if (sub) sub.classList.add('open');
        if (toggle) toggle.classList.add('expanded');
      }
    }
  });

  // Re-initialize Lucide icons for sidebar
  if (window.lucide) lucide.createIcons();

  // Apply saved language
  const lang = localStorage.getItem('guide-lang');
  if (lang) document.documentElement.lang = lang;
}

// Toggle submenu open/close
function toggleSubMenu(event, el) {
  // Don't prevent navigation — allow the link to work
  const group = el.closest('.nav-group');
  const sub = group.querySelector('.nav-group-sub');
  const isOpen = sub.classList.contains('open');

  // Close all other submenus
  document.querySelectorAll('.nav-group-sub').forEach(s => s.classList.remove('open'));
  document.querySelectorAll('.nav-group-toggle').forEach(t => t.classList.remove('expanded'));

  // Toggle this one
  if (!isOpen) {
    sub.classList.add('open');
    el.classList.add('expanded');
  }
}

// Mermaid zoom-on-click with pan/zoom controls
function setupMermaidZoom() {
  let currentScale = 1;
  const SCALE_STEP = 0.25;
  const MIN_SCALE = 0.5;
  const MAX_SCALE = 3;

  // Create modal
  const modal = document.createElement('div');
  modal.className = 'mermaid-modal';
  modal.innerHTML = `
    <div class="mermaid-modal-content" onclick="event.stopPropagation()">
      <button class="mermaid-modal-close" title="Close">&times;</button>
      <div class="mermaid-modal-toolbar">
        <div style="display:flex;gap:6px;">
          <button id="zoom-in-btn">🔍+ Zoom In</button>
          <button id="zoom-out-btn">🔍- Zoom Out</button>
          <button id="zoom-reset-btn">↺ Reset</button>
        </div>
        <span id="zoom-level" style="font-size:12px;color:#64748b;">100%</span>
      </div>
      <div class="modal-svg-container" id="modal-svg-container"></div>
    </div>
  `;
  document.body.appendChild(modal);

  const closeModal = () => { modal.classList.remove('open'); currentScale = 1; };
  modal.addEventListener('click', closeModal);
  modal.querySelector('.mermaid-modal-close').addEventListener('click', closeModal);

  // Zoom controls
  function updateZoom() {
    const svg = document.querySelector('#modal-svg-container svg');
    if (svg) svg.style.transform = `scale(${currentScale})`;
    const label = document.getElementById('zoom-level');
    if (label) label.textContent = Math.round(currentScale * 100) + '%';
  }

  modal.querySelector('#zoom-in-btn').addEventListener('click', (e) => {
    e.stopPropagation();
    currentScale = Math.min(currentScale + SCALE_STEP, MAX_SCALE);
    updateZoom();
  });
  modal.querySelector('#zoom-out-btn').addEventListener('click', (e) => {
    e.stopPropagation();
    currentScale = Math.max(currentScale - SCALE_STEP, MIN_SCALE);
    updateZoom();
  });
  modal.querySelector('#zoom-reset-btn').addEventListener('click', (e) => {
    e.stopPropagation();
    currentScale = 1;
    updateZoom();
  });

  // Mouse wheel zoom
  modal.querySelector('.mermaid-modal-content').addEventListener('wheel', (e) => {
    e.preventDefault();
    e.stopPropagation();
    if (e.deltaY < 0) currentScale = Math.min(currentScale + 0.1, MAX_SCALE);
    else currentScale = Math.max(currentScale - 0.1, MIN_SCALE);
    updateZoom();
  });

  // Keyboard: Escape to close, +/- to zoom
  document.addEventListener('keydown', (e) => {
    if (!modal.classList.contains('open')) return;
    if (e.key === 'Escape') closeModal();
    if (e.key === '+' || e.key === '=') { currentScale = Math.min(currentScale + SCALE_STEP, MAX_SCALE); updateZoom(); }
    if (e.key === '-') { currentScale = Math.max(currentScale - SCALE_STEP, MIN_SCALE); updateZoom(); }
  });

  // Drag to pan
  let isDragging = false, startX = 0, startY = 0, scrollLeft = 0, scrollTop = 0;
  const container = document.getElementById('modal-svg-container');

  container.addEventListener('mousedown', (e) => {
    isDragging = true;
    container.style.cursor = 'grabbing';
    startX = e.pageX - container.offsetLeft;
    startY = e.pageY - container.offsetTop;
    scrollLeft = container.scrollLeft;
    scrollTop = container.scrollTop;
  });
  container.addEventListener('mouseleave', () => { isDragging = false; container.style.cursor = 'grab'; });
  container.addEventListener('mouseup', () => { isDragging = false; container.style.cursor = 'grab'; });
  container.addEventListener('mousemove', (e) => {
    if (!isDragging) return;
    e.preventDefault();
    const x = e.pageX - container.offsetLeft;
    const y = e.pageY - container.offsetTop;
    container.scrollLeft = scrollLeft - (x - startX);
    container.scrollTop = scrollTop - (y - startY);
  });

  // Click on mermaid diagrams to open modal
  document.querySelectorAll('.mermaid').forEach(el => {
    el.addEventListener('click', () => {
      const svg = el.querySelector('svg');
      if (svg) {
        const container = document.getElementById('modal-svg-container');
        container.innerHTML = svg.outerHTML;
        const zoomedSvg = container.querySelector('svg');
        if (zoomedSvg) {
          zoomedSvg.style.width = '100%';
          zoomedSvg.style.height = 'auto';
          zoomedSvg.style.maxWidth = 'none';
        }
        currentScale = 1;
        updateZoom();
        modal.classList.add('open');
      }
    });
  });
}

// Run after DOM ready
if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', () => { injectNav(); setTimeout(setupMermaidZoom, 1000); });
} else {
  injectNav();
  setTimeout(setupMermaidZoom, 1000); // Wait for Mermaid to render
}
