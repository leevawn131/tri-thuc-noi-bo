export const ORG_PROFILES = {
  vinhuni: {
    orgProfile: 'vinhuni',
    orgName: 'Trường Đại học Vinh',
    orgShortName: 'ĐH Vinh',
    assistantDisplayName: 'KnowDesk AI',
    chatSubtitle: 'Hỏi nhanh văn bản & quy định Trường ĐH Vinh',
    starterPrompts: [
      {
        icon: 'qr_code_scanner',
        tag: 'Đăng ký học',
        text: 'Quy trình đăng ký học và thanh toán học phí trực tuyến qua mã QR gồm những bước nào?',
      },
      {
        icon: 'school',
        tag: 'Chứng chỉ B1',
        text: 'Lịch thi đánh giá năng lực ngoại ngữ bậc 3 (chứng chỉ B1) đợt 3 năm học 2026–2027 tổ chức khi nào?',
      },
      {
        icon: 'payments',
        tag: 'Lệ phí thi',
        text: 'Hướng dẫn đăng ký và thanh toán lệ phí thi chứng chỉ ngoại ngữ trên cổng thông tin sinh viên thực hiện ra sao?',
      },
      {
        icon: 'receipt_long',
        tag: 'Học vụ',
        text: 'Sinh viên còn nợ học phí kỳ cũ thì có đăng ký học và thanh toán kỳ mới được không?',
      },
    ],
    quickSuggestions: [
      {
        label: 'Đăng ký học & học phí',
        question: 'Quy trình đăng ký học và thanh toán học phí trực tuyến qua mã QR gồm những bước nào?',
      },
      {
        label: 'Lịch thi chứng chỉ B1',
        question: 'Lịch thi đánh giá năng lực ngoại ngữ bậc 3 (chứng chỉ B1) đợt 3 năm học 2026–2027 tổ chức khi nào?',
      },
      {
        label: 'Nộp lệ phí thi ngoại ngữ',
        question: 'Hướng dẫn đăng ký và thanh toán lệ phí thi chứng chỉ ngoại ngữ trên cổng thông tin sinh viên thực hiện ra sao?',
      },
    ],
  },
  enterprise: {
    orgProfile: 'enterprise',
    orgName: 'Tổ chức / Doanh nghiệp nội bộ',
    orgShortName: 'Nội bộ',
    assistantDisplayName: 'KnowDesk AI',
    chatSubtitle: 'Tra cứu quy chế, quy trình và văn bản nội bộ',
    starterPrompts: [
      {
        icon: 'policy',
        tag: 'Quy chế',
        text: 'Văn bản quy định hiện hành về quy trình phê duyệt hồ sơ nội bộ gồm những bước nào?',
      },
      {
        icon: 'event',
        tag: 'Thời hạn',
        text: 'Thời hạn tiếp nhận và giải quyết yêu cầu hỗ trợ nội bộ là bao nhiêu ngày làm việc?',
      },
      {
        icon: 'payments',
        tag: 'Tài chính',
        text: 'Quy trình thanh toán và quyết toán chứng từ nội bộ yêu cầu những giấy tờ nào?',
      },
      {
        icon: 'fact_check',
        tag: 'Phạm vi',
        text: 'Những văn bản nào hiện đang còn hiệu lực trong phạm vi đơn vị của tôi?',
      },
    ],
    quickSuggestions: [
      {
        label: 'Quy trình phê duyệt',
        question: 'Quy trình phê duyệt hồ sơ nội bộ hiện hành gồm những bước nào?',
      },
      {
        label: 'Thời hạn giải quyết',
        question: 'Thời hạn xử lý yêu cầu nội bộ là bao nhiêu ngày làm việc?',
      },
      {
        label: 'Chứng từ thanh toán',
        question: 'Hồ sơ thanh toán và quyết toán nội bộ cần những tài liệu gì?',
      },
    ],
  },
};

export function resolveOrgProfile(branding) {
  const code = branding?.orgProfile === 'enterprise' ? 'enterprise' : 'vinhuni';
  const preset = ORG_PROFILES[code];
  return {
    ...preset,
    orgName: branding?.orgName || preset.orgName,
    orgShortName: branding?.orgShortName || preset.orgShortName,
    assistantDisplayName: branding?.assistantDisplayName || preset.assistantDisplayName,
  };
}
