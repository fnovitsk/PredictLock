const ICON_SIZE_PX = 64
const RING_WIDTH_PX = 7

export async function ringedPortrait(url: string, color: string): Promise<string> {
  const image = new Image()
  image.src = url
  await image.decode()
  const canvas = document.createElement('canvas')
  canvas.width = ICON_SIZE_PX
  canvas.height = ICON_SIZE_PX
  const context = canvas.getContext('2d')
  if (context === null) {
    throw new Error('Canvas 2D is not available')
  }
  const center = ICON_SIZE_PX / 2
  const radius = center - RING_WIDTH_PX / 2
  context.save()
  context.beginPath()
  context.arc(center, center, radius, 0, Math.PI * 2)
  context.clip()
  const scale = ICON_SIZE_PX / Math.min(image.naturalWidth, image.naturalHeight)
  context.drawImage(image, 0, 0, image.naturalWidth * scale, image.naturalHeight * scale)
  context.restore()
  context.beginPath()
  context.arc(center, center, radius, 0, Math.PI * 2)
  context.lineWidth = RING_WIDTH_PX
  context.strokeStyle = color
  context.stroke()
  return canvas.toDataURL()
}
