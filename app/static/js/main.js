// main.js — frontend logic shared by the pages

// HOME and ABOUT: the cork board is laid out at one size and scaled down to fit
// the window, so it keeps its proportions everywhere. Phones get a one-column
// board from the stylesheet instead, at full size.
const board = document.querySelector('.corkboard');

if (board) {
  const fitBoard = () => {
    board.style.zoom = 1;
    if (window.innerWidth <= 820) return;
    const scale = Math.min(1,
      (window.innerWidth - 40) / board.offsetWidth,
      (window.innerHeight - 68) / board.offsetHeight);
    board.style.zoom = scale;
  };
  fitBoard();
  window.addEventListener('resize', fitBoard);
}

// FINAL.HTML: clicking a thumbnail opens it next to its Grad-CAM heatmap,
// which highlights the parts of the photo that drove the model's prediction.
const viewer = document.getElementById('viewer');

if (viewer) {
  const photo = document.getElementById('viewerPhoto');
  const heatmap = document.getElementById('viewerHeatmap');
  const caption = document.getElementById('viewerCaption');

  document.querySelectorAll('[data-image]').forEach(button => {
    button.addEventListener('click', () => {
      const imagePath = button.dataset.image;
      photo.src = imagePath;
      heatmap.removeAttribute('src');
      caption.textContent = button.dataset.caption;
      viewer.showModal();

      fetch('/gradcam', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ image_path: imagePath })
      })
        .then(response => response.json())
        .then(data => {
          if (data.error) throw new Error(data.error);
          heatmap.src = data.gradcam_url;
        })
        .catch(error => console.error('Grad-CAM failed:', error));
    });
  });

  viewer.querySelector('[data-close]').addEventListener('click', () => viewer.close());

  // Clicking the dimmed area outside the window closes it too
  viewer.addEventListener('click', event => {
    if (event.target === viewer) viewer.close();
  });
}
