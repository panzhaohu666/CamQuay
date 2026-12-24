// Original miniature scenes for offline demonstrations. Ground coordinates run
// along the building and towards the camera; height is measured from the floor.
export function drawDemoFrame(
  ctx: CanvasRenderingContext2D,
  deviceId: number,
  seconds: number,
): void {
  const { width, height } = ctx.canvas
  const scene = (deviceId - 1) % 4
  const time = seconds + deviceId * 1.37
  const ink = '#273840'
  const white = '#f3f3e9'
  const yellow = '#f6b835'
  const shade = 'rgba(16,36,49,.23)'
  const steel = '#91acb4'
  const deep = '#405665'
  const glass = '#466677'
  type Point = [number, number]
  function project(x: number, y: number, z: number): Point {
    return [
      480 + (x - 480) * 0.94 - (y - 270) * 0.5,
      270 + (y - 270) * 0.8 + (x - 480) * 0.17 - z * 0.88,
    ]
  }
  function polygon(color: string, ...points: Point[]) {
    ctx.fillStyle = color
    ctx.beginPath()
    ctx.moveTo(...points[0])
    for (let i = 1; i < points.length; i++) ctx.lineTo(...points[i])
    ctx.closePath()
    ctx.fill()
  }
  function disc(x: number, y: number, z: number, radius: number, color: string, ratio = 1) {
    ctx.fillStyle = color
    ctx.beginPath()
    ctx.ellipse(...project(x, y, z), radius, radius * ratio, 0, 0, Math.PI * 2)
    ctx.fill()
  }
  function floor(x: number, y: number, w: number, d: number, color: string, z = 0) {
    polygon(
      color,
      project(x, y, z),
      project(x + w, y, z),
      project(x + w, y + d, z),
      project(x, y + d, z),
    )
  }
  function face(x: number, y: number, z: number, w: number, h: number, color: string) {
    polygon(
      color,
      project(x, y, z),
      project(x + w, y, z),
      project(x + w, y, z + h),
      project(x, y, z + h),
    )
  }
  function box(x: number, y: number, w: number, d: number, h: number, color: string, z = 0) {
    face(x, y + d, z, w, h, color)
    const side: Point[] = [
      project(x + w, y, z),
      project(x + w, y + d, z),
      project(x + w, y + d, z + h),
      project(x + w, y, z + h),
    ]
    polygon(color, ...side)
    polygon(shade, ...side)
    floor(x, y, w, d, color, z + h)
    floor(x, y, w, d, 'rgba(255,255,255,.23)', z + h)
  }

  function tree(x: number, y: number, r: number) {
    disc(x + 20, y, 0, r * 1.3, shade, 0.52)
    box(x - 5, y - 5, 10, 10, r * 1.6, '#695d4d')
    disc(x, y, r * 1.7, r, '#305e52')
    disc(x - 9, y, r * 1.96, r * 0.85, '#538465')
    disc(x - r * 0.37, y, r * 2.34, r * 0.52, '#83a96e')
    disc(x + r * 0.34, y, r * 2.16, r * 0.33, '#679561')
  }
  function car(x: number, y: number, color: string) {
    floor(x - 4, y - 3, 165, 85, shade)
    for (const wheel of [x + 26, x + 115]) {
      disc(wheel, y + 65, 13, 14, ink)
      disc(wheel, y + 65, 13, 7, steel)
    }
    box(x, y, 142, 66, 19, color, 14)
    face(x + 3, y + 66, 17, 135, 3, shade)
    face(x + 130, y + 66, 24, 12, 8, '#fffae0')
    face(x, y + 66, 24, 9, 8, '#cb433d')
    const a = project(x + 12, y + 63, 33),
      b = project(x + 37, y + 63, 54),
      c = project(x + 87, y + 63, 54),
      d = project(x + 111, y + 63, 33)
    polygon(glass, a, b, c, d)
    face(x + 57, y + 63, 33, 5, 21, ink)
    floor(x + 37, y + 3, 50, 60, color, 54)
    polygon('#7a9ca8', project(x + 12, y + 3, 33), project(x + 37, y + 3, 54), b, a)
    polygon('#314b5f', project(x + 87, y + 3, 54), project(x + 111, y + 3, 33), d, c)
    polygon(
      '#638491',
      project(x + 87, y + 3, 54),
      project(x + 111, y + 3, 33),
      project(x + 111, y + 26, 33),
      c,
    )
    box(x + 90, y + 64, 12, 6, 5, color, 33)
  }
  function barrier(x: number, y: number) {
    box(x, y, 28, 29, 70, yellow)
    face(x + 4, y + 29, 47, 20, 15, ink)
    box(x + 8, y - 130, 8, 137, 9, white, 52)
    for (let i = 0; i < 4; i++) box(x + 8, y - i * 34 - 15, 8, 15, 9, '#d34d40', 52)
  }
  function gate() {
    floor(-320, 176, 1700, 356, '#778387')
    for (let x = -200; x < 1200; x += 104) floor(x, 352, 62, 5, white)
    for (const y of [183, 517]) floor(-220, y, 1500, 5, white)
    for (let i = 0; i < 9; i++) floor(120, 196 + i * 36, 112, 17, '#c9d2cc')
    floor(-300, 36, 1600, 128, '#bfbdab')
    box(-300, 159, 1600, 16, 8, '#d7d7ca')
    for (let i = 0; i < 12; i++) {
      const x = i * 95 - 180
      box(x, 41, 9, 9, 70, deep)
      tree(x + 28, 25, 32 + (i % 3) * 6)
    }
    box(-180, 40, 1240, 5, 8, deep, 45)
    // Gatehouse with glazed corners and a projecting roof.
    floor(338, 76, 261, 129, shade)
    box(325, 58, 215, 116, 121, '#deded1')
    face(338, 174, 43, 190, 67, glass)
    for (let i = 0; i < 4; i++) face(343 + i * 48, 174, 43, 4, 67, steel)
    face(338, 174, 83, 190, 5, '#8fb3bd')
    box(539, 68, 2, 99, 66, glass, 43)
    box(312, 46, 242, 142, 12, '#426778', 120)
    floor(322, 56, 222, 122, '#acbdbb', 133)
    box(375, 84, 81, 58, 10, '#dfe6df', 133)
    barrier(515, 330)
    for (const x of [305, 697, 803, 910]) box(x, 177, 13, 13, 42, yellow)
    for (const x of [315, 700, 1015]) {
      floor(x, 421, 54, 12, white)
      polygon(white, project(x + 53, 405, 0), project(x + 86, 427, 0), project(x + 53, 449, 0))
    }
    car(708, 227, '#315366')
    car(((time * 81 + 360) % 1470) - 235, 391, '#e8e8df')
    box(0, 539, 1250, 18, 9, '#d6ceb8')
    for (let i = 0; i < 7; i++) tree(i * 193 + 14, 609, 48 + (i % 2) * 16)
  }
  function person(x: number, y: number, shirt: string) {
    const stride = Math.sin(time * 5) * 8
    disc(x + 8, y, 0, 27, shade, 0.43)
    for (const side of [-1, 1]) {
      const foot = x + stride * side
      polygon(
        ink,
        project(x - 7, y, 44),
        project(x + 7, y, 44),
        project(foot + 5, y + side * 5, 4),
        project(foot - 4, y + side * 5, 4),
      )
      disc(foot + 2, y + side * 5, 4, 7, ink, 0.55)
    }
    disc(x, y, 57, 15, shirt, 1.72)
    disc(x - stride, y + 6, 49, 6, '#e3ad87')
    disc(x, y, 86, 11, '#dfb194')
    disc(x - 2, y, 92, 11, '#302e2c', 0.83)
  }
  function lobby() {
    for (let i = -3; i < 14; i++)
      for (let j = -1; j < 9; j++)
        floor(i * 96, j * 96, 95, 95, (i + j) % 2 ? '#d4d1c6' : '#dad8cf')
    for (let i = 0; i < 5; i++) {
      const x = i * 117 - 250
      face(x, 144, 0, 117, 369, '#81a7b5')
      face(x, 144, 0, 117, 94, '#62939a')
      face(x, 144, 34, 117, 11, '#aac4c8')
      floor(x, 144, 13, 492, 'rgba(104,131,145,.15)')
      floor(x + 15, 144, 100, 321, 'rgba(255,255,255,.26)')
      box(x, 134, 10, 11, 390, deep)
    }
    box(304, 96, 462, 48, 325, '#a57550')
    for (let x = 305; x < 765; x += 14) face(x, 144, 0, 3, 320, '#815d49')
    face(417, 144, 86, 189, 89, '#354e52')
    for (let i = 0; i < 3; i++) face(490 + i * 17, 144, 113, 11, 21 + i * 9, '#e6bd81')
    for (let x = 775; x < 1100; x += 157) {
      face(x, 144, 0, 157, 310, '#b7b9b4')
      face(x + 11, 144, 0, 130, 197, deep)
      face(x + 17, 144, 0, 118, 186, '#839196')
      face(x + 75, 144, 0, 3, 186, deep)
    }
    for (const x of [160, 750]) {
      box(x, 191, 49, 49, 48, '#ece6da')
      for (let i = 0; i < 7; i++)
        disc(x + 23 + Math.sin(i * 4) * 22, 216, 72 + i * 9, 12, i % 2 ? '#537b57' : '#356251', 1.9)
    }
    floor(350, 241, 350, 117, shade)
    box(318, 244, 353, 77, 83, '#efe7d6')
    face(318, 321, 6, 353, 11, '#9e8264')
    face(318, 321, 17, 353, 5, '#fff2bf')
    box(312, 237, 365, 89, 8, '#faf8f0', 83)
    for (const x of [375, 541]) box(x, 263, 67, 9, 33, ink, 90)
    person(1050 - ((time * 43 + 213) % 1360), 398, '#335672')
    for (const x of [107, 230, 353]) {
      floor(x, 446, 52, 130, shade)
      box(x, 442, 30, 122, 67, steel)
      floor(x + 1, 444, 28, 118, ink, 68)
      floor(x + 5, 527, 20, 8, '#61efbd', 69)
      box(x + 30, 500, 58, 3, 51, '#87bcbf99', 12)
    }
    box(724, 504, 283, 102, 25, '#738d86')
    box(724, 565, 283, 39, 54, '#446863')
    for (const x of [724, 815, 906]) box(x, 493, 88, 69, 9, '#64837d', 24)
  }
  function garage() {
    face(-270, 126, 0, 1530, 370, '#586469')
    face(-270, 126, 25, 1530, 73, '#bc882d')
    face(-270, 126, 100, 1530, 8, '#d1d3c9')
    for (let x = -200; x < 1100; x += 228) {
      box(x, 112, 49, 37, 300, '#828584')
      face(x, 149, 6, 49, 74, ink)
      for (let i = 0; i < 3; i++) face(x, 149, i * 23 + 15, 49, 9, yellow)
      floor(x, 153, 5, 126, '#aab4b3')
      floor(x + 8, 273, 180, 4, '#aab4b3')
      box(x + 24, 114, 169, 12, 9, '#e6fff9', 164)
      disc(x + 100, 244, 0, 82, 'rgba(213,255,243,.11)', 0.6)
    }
    box(-260, 142, 1400, 15, 9, '#893d34', 202)
    car(65, 181, '#d3d4cb')
    car(510, 181, '#53718a')
    car(732, 181, '#a0a4a2')
    for (let x = -200; x < 1300; x += 125) floor(x, 396, 65, 5, '#b7b7a9')
    for (const x of [204, 715]) {
      floor(x, 318, 66, 15, white)
      polygon(white, project(x + 60, 300, 0), project(x + 107, 326, 0), project(x + 60, 352, 0))
    }
    const x = ((time * 71 + 416) % 1540) - 246
    polygon(
      'rgba(255,242,193,.21)',
      project(x + 133, 436, 1),
      project(x + 326, 402, 0),
      project(x + 326, 539, 0),
      project(x + 133, 492, 1),
    )
    car(x, 430, '#b74736')
    floor(-220, 526, 1520, 9, yellow)
    for (let i = 0; i < 40; i++)
      polygon(
        yellow,
        project(i * 50, 542, 0),
        project(i * 50 + 18, 542, 0),
        project(i * 50 + 116, 640, 0),
        project(i * 50 + 98, 640, 0),
      )
    for (const x of [249, 950]) {
      box(x, 584, 57, 57, 320, '#939997')
      box(x, 584, 57, 57, 83, '#dbae32')
      for (let i = 0; i < 3; i++) box(x, 584, 57, 57, 14, ink, i * 27)
      box(x, 584, 57, 57, 57, '#1b6b79', 139)
    }
  }
  function dock() {
    face(-250, 175, 0, 1520, 410, '#959fa0')
    for (let x = -250; x < 1200; x += 25) face(x, 175, 0, 4, 380, '#859393')
    for (let x = -125; x < 1100; x += 290) {
      face(x, 175, 20, 212, 204, deep)
      face(x + 11, 175, 22, 190, 187, '#586f7b')
      for (let h = 34; h < 208; h += 14) face(x + 12, 175, h, 188, 3, '#7e969e')
      for (let i = 0; i < 3; i++) face(x + 25 + i * 54, 175, 75, 41, 20, ink)
      box(x - 9, 157, 225, 39, 9, '#486372', 218)
      box(x + 222, 177, 22, 14, 44, ink, 72)
      disc(x + 233, 192, 101, 6, x === 455 ? '#91f5b8' : '#ff8957')
      floor(x - 18, 193, 4, 215, white)
    }
    box(-260, 175, 1500, 61, 33, '#6c736e')
    for (let i = 0; i < 32; i++) face(i * 41 - 100, 236, 8, 19, 19, yellow)
    for (const x of [86, 329, 644, 921]) box(x, 243, 12, 13, 64, yellow)
    function pallet(x: number, y: number) {
      box(x, y, 91, 59, 7, '#8b6040')
      box(x + 2, y + 1, 87, 56, 54, '#bc8454', 8)
      for (const k of [19, 64]) {
        face(x + k, y + 57, 9, 5, 53, '#e6ce9a')
        floor(x + k, y + 1, 5, 56, '#ebd9aa', 62)
      }
      face(x + 31, y + 57, 22, 20, 14, white)
    }
    floor(371, 242, 410, 138, shade)
    for (const x of [426, 625]) disc(x, 344, 23, 23, ink)
    box(358, 231, 260, 119, 119, '#d8dddc', 35)
    face(358, 350, 45, 260, 27, '#315d77')
    box(622, 238, 86, 110, 92, '#337d90', 24)
    face(640, 348, 72, 58, 36, ink)
    box(700, 241, 9, 102, 41, glass, 71)
    box(610, 238, 107, 112, 6, '#57939b', 116)
    for (const x of [409, 468, 652]) {
      disc(x, 350, 21, 24, ink)
      disc(x, 350, 21, 12, steel)
    }
    for (const x of [5, 103, 201, 797, 895]) pallet(x, 275)
    const lift = ((time * 54 + 265) % 1560) - 297
    floor(lift, 428, 255, 86, shade)
    box(lift, 425, 118, 75, 44, '#e89d30', 12)
    box(lift + 45, 442, 44, 44, 32, ink, 54)
    for (const end of [427, 493]) {
      for (const j of [19, 99]) box(lift + j, end, 6, 6, 79, ink, 52)
    }
    box(lift + 9, 422, 105, 83, 7, '#ecaa2d', 129)
    box(lift + 120, 431, 9, 61, 160, ink)
    box(lift + 127, 442, 106, 52, 6, deep, 5)
    for (const j of [21, 97]) {
      disc(lift + j, 500, 16, 18, ink)
      disc(lift + j, 500, 16, 9, steel)
    }
    pallet(lift + 137, 433)
    for (let i = 0; i < 10; i++) pallet(i * 109, 588)
  }

  ctx.save()
  try {
    ctx.resetTransform()
    ctx.clearRect(0, 0, width, height)
    ctx.scale(width / 960, height / 540)
    ctx.fillStyle = ['#88a274', '#bfbcb4', '#4d5a61', '#999e9a'][scene]
    ctx.fillRect(0, 0, 960, 540)
    if (scene === 1 || scene === 3) {
      ctx.translate(960, 0)
      ctx.scale(-1, 1)
    }
    ;[gate, lobby, garage, dock][scene]()
    const light = ctx.createLinearGradient(200, 0, 785, 540)
    light.addColorStop(0, scene === 2 ? '#11292e55' : '#ffe7b82d')
    light.addColorStop(0.53, '#31425200')
    light.addColorStop(1, '#14233349')
    ctx.fillStyle = light
    ctx.fillRect(0, 0, 960, 540)
  } finally {
    ctx.restore()
  }
}
