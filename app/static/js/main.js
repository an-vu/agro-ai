// main.js — frontend logic shared by the pages

// EVERY PAGE: the cork board is laid out at one size and scaled proportionally
// to fill the window (up to 1.5 times), so it looks the same everywhere. Phones
// get a one-column board from the stylesheet instead, at full size.
const board = document.querySelector('.corkboard');

if (board) {
  const fitBoard = () => {
    board.style.zoom = 1;
    if (window.innerWidth <= 820) return;
    const scale = Math.min(1.5,
      (window.innerWidth - 42) / board.offsetWidth,
      (window.innerHeight - 42) / board.offsetHeight);
    board.style.zoom = scale;
  };
  fitBoard();
  window.addEventListener('resize', fitBoard);
}

// RESULTS AND REPORT: clicking a thumbnail opens it next to its Grad-CAM heatmap,
// which highlights the parts of the photo that drove the model's prediction.
// The viewer's data-source says whose model draws it: the session's, or the
// saved report's.
const viewer = document.getElementById('viewer');

if (viewer) {
  const photo = document.getElementById('viewerPhoto');
  const heatmap = document.getElementById('viewerHeatmap');
  const caption = document.getElementById('viewerCaption');

  // Ask the server to draw a photo's heatmap, then show it in the given image
  const showHeatmap = (imagePath, img) =>
    fetch('/gradcam', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ image_path: imagePath, source: viewer.dataset.source })
    })
      .then(response => response.json())
      .then(data => {
        if (data.error) throw new Error(data.error);
        img.src = data.gradcam_url;
      })
      .catch(error => console.error('Grad-CAM failed:', error));

  document.querySelectorAll('[data-image]').forEach(button => {
    button.addEventListener('click', () => {
      photo.src = button.dataset.image;
      heatmap.removeAttribute('src');
      caption.textContent = button.dataset.caption;
      viewer.showModal();
      showHeatmap(button.dataset.image, heatmap);
    });
  });

  // REPORT.HTML: the photo pinned up as "Where it looked" turns into its heatmap
  document.querySelectorAll('img[data-heatmap]').forEach(img => showHeatmap(img.dataset.heatmap, img));

  viewer.querySelector('[data-close]').addEventListener('click', () => viewer.close());

  // Clicking the dimmed area outside the window closes it too
  viewer.addEventListener('click', event => {
    if (event.target === viewer) viewer.close();
  });
}
