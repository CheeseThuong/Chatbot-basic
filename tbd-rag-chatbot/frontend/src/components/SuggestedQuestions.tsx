// Component hien thi cac cau hoi goi y
// 6 cau hoi mau tieng Viet, click de gui luon vao chat

interface SuggestedQuestionsProps {
  onSelect: (question: string) => void;
  disabled?: boolean;
}

// Danh sach cau hoi goi y theo yeu cau du an
const SUGGESTED_QUESTIONS = [
  'Học phí ngành Công nghệ thông tin là bao nhiêu?',
  'Trường có những ngành nào?',
  'Học phí có tăng qua các năm không?',
  'Trường có học bổng không?',
  'Thông tin liên hệ tuyển sinh là gì?',
  'Phương thức xét tuyển của trường là gì?',
];

export function SuggestedQuestions({ onSelect, disabled = false }: SuggestedQuestionsProps) {
  return (
    <div className="card suggested-questions">
      <div className="card-header">Câu Hỏi Gợi Ý</div>
      <div className="suggestions-grid">
        {SUGGESTED_QUESTIONS.map((question) => (
          <button
            key={question}
            className="suggestion-btn"
            onClick={() => onSelect(question)}
            disabled={disabled}
            type="button"
          >
            {question}
          </button>
        ))}
      </div>
    </div>
  );
}
