const TINT_SIZE_PX = 64

export async function tintImage(url: string, color: string): Promise<string> {
  const image = new Image()
  image.src = url
  await image.decode()
  const canvas = document.createElement('canvas')
  canvas.width = TINT_SIZE_PX
  canvas.height = TINT_SIZE_PX
  const context = canvas.getContext('2d')
  if (context === null) {
    throw new Error('Canvas 2D is not available')
  }
  const scale = TINT_SIZE_PX / Math.max(image.naturalWidth, image.naturalHeight)
  const width = image.naturalWidth * scale
  const height = image.naturalHeight * scale
  context.drawImage(image, (TINT_SIZE_PX - width) / 2, (TINT_SIZE_PX - height) / 2, width, height)
  context.globalCompositeOperation = 'source-in'
  context.fillStyle = color
  context.fillRect(0, 0, TINT_SIZE_PX, TINT_SIZE_PX)
  return canvas.toDataURL()
}
