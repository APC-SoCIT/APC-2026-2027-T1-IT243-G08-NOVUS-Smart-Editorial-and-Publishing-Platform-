/* One place that sets up the PDF engine, shared by the reader and the cards. */
import * as pdfjsLib from 'pdfjs-dist'
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url'

pdfjsLib.GlobalWorkerOptions.workerSrc = workerUrl

export const getDocument = (options) => pdfjsLib.getDocument(options)
