// Thumbnail model of a rendered slide (see backend app/presentation/thumb.py): the shapes of the real file, in inches on a 10 x 5.625 canvas.

export type ThumbPara = { t: string; s: number; b: boolean; c: string; a: 'l' | 'c' | 'r' };
export type ThumbCell = { x: number; y: number; w: number; h: number; fill: string | null; paras: ThumbPara[] };
export type ThumbItem = {
  k: 'rect' | 'round' | 'oval' | 'chevron' | 'pentagon' | 'diamond' | 'line' | 'text' | 'table';
  x: number; y: number; w?: number; h?: number; x2?: number; y2?: number;
  fill?: string | null; line?: string; arrow?: boolean; dash?: boolean;
  paras?: ThumbPara[]; va?: 't' | 'm' | 'b'; rows?: ThumbCell[][];
};
export type ThumbModel = { w: number; h: number; title: string; items: ThumbItem[] };
