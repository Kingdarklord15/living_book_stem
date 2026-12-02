export type NavSection =
  | 'home'
  | 'read'
  | 'explore'
  | 'ask'
  | 'learn'
  | 'research'
  | 'studio'
  | 'library';

export interface SectionRef {
  level: number;
  title: string;
  pdf_page: number;
  book_page: string;
  chapter_id: string;
}

export interface ChapterMeta {
  id: string;
  number: number | null;
  title: string;
  authors: string;
  pdf_start_page: number;
  pdf_end_page: number;
  book_start_page: string;
  book_end_page: string;
  page_count: number;
  sections: SectionRef[];
}

export interface FigureItem {
  figure_id: string;
  caption: string;
  chapter_id: string;
  chapter_number: number | null;
  chapter_title: string;
  section: string;
  pdf_page: number;
  book_page: string;
  image_filename: string | null;
}

export interface TableItem {
  table_id: string;
  caption: string;
  chapter_id: string;
  chapter_number: number | null;
  chapter_title: string;
  section: string;
  pdf_page: number;
  book_page: string;
}

export interface BookManifest {
  book: {
    title: string;
    editors: string[];
    publisher: string;
    year: number;
    isbn_hardcover: string;
    e_isbn: string;
    doi: string;
    total_pdf_pages: number;
  };
  stats: {
    total_pdf_pages: number;
    total_chapters: number;
    total_sections: number;
    total_figures: number;
    total_figure_images: number;
    total_tables: number;
    total_references: number;
    ocr_needed_pages: number[];
  };
  chapters: ChapterMeta[];
  figures: FigureItem[];
  tables: TableItem[];
}

export interface PageBlock {
  index: number;
  type: 'heading' | 'paragraph' | 'figure_caption' | 'table_caption' | 'equation' | 'reference';
  text: string;
  section: string;
  bbox: number[];
}

export interface BookPage {
  pdf_page: number;
  book_page: string;
  chapter_id: string;
  chapter_number: number | null;
  chapter_title: string;
  section: string;
  text: string;
  blocks: PageBlock[];
  char_count: number;
  figures: FigureItem[];
  tables: TableItem[];
}

/** Result of the content grounding audit (backend/scripts/audit_grounding.py). */
export interface Grounding {
  page_supported: boolean;
  term_support?: number;
  reanchored?: boolean;
  original_pdf_page?: number;
  method?: string;
}

export interface Citation {
  chunk_id: string;
  chapter_id: string;
  chapter_number: number | null;
  chapter_title: string;
  section: string;
  pdf_page: number;
  book_page: string;
  supporting_passage: string;
  quote_verified?: boolean;
  rerank_score?: number;
}

export interface EvidencePassage {
  chunk_id: string;
  chapter_id: string;
  chapter_number: number | null;
  chapter_title: string;
  section: string;
  pdf_page: number;
  book_page: string;
  text: string;
  rerank_score?: number;
  cross_encoder_logit?: number;
  dense_rank?: number | null;
  bm25_rank?: number | null;
}

export interface VerifiedClaim {
  statement: string;
  chunk_id: string;
  chapter_id: string;
  chapter_number: number | null;
  chapter_title: string;
  section: string;
  pdf_page: number;
  book_page: string;
  verbatim_quote: string;
  quote_verified: boolean;
  pdf_verified?: boolean;
  support_level?: 'verified' | 'partial';
  notes?: string[];
}

export interface AskResponse {
  answer: string;
  intuitive_summary: string;
  technical_answer: string;
  uncertainty_note?: string;
  has_sufficient_evidence: boolean;
  confidence: 'high' | 'medium' | 'low' | 'insufficient';
  citations: Citation[];
  verified_claims: VerifiedClaim[];
  evidence_passages: EvidencePassage[];
  related_figures: FigureItem[];
  verification: {
    status: string;
    verified_claims: number;
    dropped_claims: number;
    quotes_verified: number;
    quotes_unverified?: number;
    unsupported_inline_page_refs?: number[];
  };
  llm_unavailable?: boolean;
  direct_answer?: string;
  misconception_correction?: string;
  equations_and_definitions?: string;
  figure_explanations?: {
    figure_id: string;
    pdf_page: number;
    book_page: string;
    caption: string;
    from_caption: string;
    caption_confirmed: boolean | null;
    from_text: string;
    inferred: string;
  }[];
  verification_notes?: string[];
  confidence_breakdown?: Record<string, number | boolean | string>;
  model_used: string;
}

export interface ChapterIntelligence {
  chapter_id: string;
  chapter_number: number;
  title: string;
  authors: string;
  pdf_start_page: number;
  pdf_end_page: number;
  book_start_page: string;
  book_end_page: string;
  executive_summary: string;
  important_concepts: { name: string; explanation: string; pdf_page: number; book_page: string; grounding?: Grounding }[];
  key_arguments: { argument: string; pdf_page: number; book_page: string; grounding?: Grounding }[];
  important_definitions: { term: string; definition: string; pdf_page: number; book_page: string; grounding?: Grounding }[];
  examples_and_applications: { title: string; detail: string; pdf_page: number; book_page: string; grounding?: Grounding }[];
  important_quotations: { quote: string; context: string; pdf_page: number; book_page: string; verified: boolean; grounding?: Grounding }[];
  connections_to_other_chapters: { target_chapter_number: number; relationship: string; pdf_page: number; book_page: string; grounding?: Grounding }[];
  study_questions: { question: string; grounded_answer: string; difficulty: string; pdf_page: number; book_page: string; grounding?: Grounding }[];
}

export interface KGNode {
  id: string;
  label: string;
  chapter_id: string;
  chapter_number: number;
  topic: string;
  pdf_page: number;
  book_page: string;
  summary: string;
  key_takeaway: string;
  grounding?: Grounding;
}

export interface KGEdge {
  id: string;
  source: string;
  target: string;
  relation: string;
  label: string;
}

export interface KnowledgeGraphData {
  nodes: KGNode[];
  edges: KGEdge[];
  topics: string[];
}

export interface VisualDiagram {
  id: string;
  title: string;
  type: 'flowchart' | 'timeline' | 'process' | 'concept_map' | 'comparison';
  subtitle: string;
  chapters: number[];
  steps?: {
    id: string;
    label: string;
    detail: string;
    chapter_number: number;
    pdf_page: number;
    book_page: string;
    tag?: string;
    next_ids?: string[];
    grounding?: Grounding;
    audit_note?: string;
  }[];
  comparison_rows?: {
    modality: string;
    signal_mechanism: string;
    spatial_resolution: string;
    primary_information: string;
    key_limitation: string;
    chapter_number: number;
    pdf_page: number;
    book_page?: string;
    grounding?: Grounding;
    audit_note?: string;
  }[];
}

export interface Flashcard {
  id: string;
  chapter_id: string;
  chapter_number: number;
  chapter_title: string;
  front: string;
  back: string;
  topic: string;
  difficulty: 'foundational' | 'intermediate' | 'advanced';
  pdf_page: number;
  book_page: string;
  grounding?: Grounding;
  source?: 'generated';
  evidence_quote?: string;
  is_due: boolean;
  srs: {
    ease_factor: number;
    interval_days: number;
    repetitions: number;
    next_review_at: string;
    times_reviewed: number;
    times_correct: number;
  };
}

export interface QuizQuestion {
  id: string;
  chapter_id: string;
  chapter_number: number;
  chapter_title: string;
  question: string;
  options: string[];
  correct_index: number;
  explanation: string;
  topic: string;
  difficulty: 'foundational' | 'intermediate' | 'advanced';
  type: 'mcq' | 'concept';
  pdf_page: number;
  book_page: string;
  grounding?: Grounding;
  source?: 'generated';
  evidence_quote?: string;
}

export interface BookmarkItem {
  id: number;
  pdf_page: number;
  book_page: string;
  chapter_id: string;
  chapter_title: string;
  label: string;
  created_at: string;
}

export interface HighlightItem {
  id: number;
  pdf_page: number;
  book_page: string;
  chapter_id: string;
  paragraph_index: number;
  text_excerpt: string;
  color: string;
  note: string;
  created_at: string;
}

export interface NoteItem {
  id: number;
  title: string;
  content: string;
  chapter_id: string;
  pdf_page: number | null;
  book_page: string;
  tags: string[];
  note_type: string;
  created_at: string;
  updated_at: string;
}

export interface SavedInsightItem {
  id: number;
  question: string;
  answer: string;
  citations: Citation[];
  confidence: string;
  created_at: string;
}
