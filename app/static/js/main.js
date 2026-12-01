// main.js — frontend logic shared by the pages

// FINAL.HTML: clicking a thumbnail shows it next to its Grad-CAM heatmap,
// which highlights the parts of the image that drove the model's prediction.
function showGradCAM(imagePath) {
  fetch('/gradcam', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ image_path: imagePath })
  })
    .then(response => response.json())
    .then(data => {
      if (data.error) throw new Error(data.error);
      document.getElementById('originalImage').src = imagePath;
      document.getElementById('gradcamImage').src = data.gradcam_url;
      document.getElementById('gradcamModal').style.display = 'block';
    })
    .catch(error => console.error('Grad-CAM failed:', error));
}
