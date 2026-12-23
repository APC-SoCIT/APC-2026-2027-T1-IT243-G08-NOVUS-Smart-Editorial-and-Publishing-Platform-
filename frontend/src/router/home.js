/* Where each role lands. */
const HOME = { WRITER: '/writer', EDITOR: '/editor', PUBLISHER: '/publisher',
               GRAPHIC_DESIGNER: '/designer', ADMIN: '/editor', READER: '/read' }
export const homeOf = (role) => HOME[role] || '/read'
