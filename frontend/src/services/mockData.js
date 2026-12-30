// Dữ liệu demo mô phỏng cho giai đoạn phát triển Frontend độc lập (trước khi nối API Gateway).
// Khi chạy thực tế với Backend, đặt VITE_USE_MOCK_API=false trong file .env.

export const DOCUMENT_TYPES = [
  'Kế hoạch',
  'Quy định',
  'Thông báo',
  'Quyết định',
  'Hướng dẫn',
  'Công văn',
  'Quy trình',
  'Biên bản',
  'Khác',
];

export const DOCUMENT_CATEGORIES = DOCUMENT_TYPES;

export const VALIDITY_STATUS_OPTIONS = [
  { value: 'ALL', label: 'Tất cả hiệu lực' },
  { value: 'ACTIVE', label: 'Còn hiệu lực' },
  { value: 'EXPIRING_SOON', label: 'Sắp hết hạn' },
  { value: 'EXPIRED', label: 'Hết hiệu lực' },
  { value: 'UPCOMING', label: 'Chưa có hiệu lực' },
  { value: 'NO_EXPIRY', label: 'Không thời hạn' },
  { value: 'UNKNOWN', label: 'Chưa rõ thời hạn' },
  { value: 'CONFLICT', label: 'Xung đột ngày' },
];

export const DEPARTMENT_OPTIONS = [
  'Ban Giám hiệu',
  'Phòng Đào tạo',
  'Phòng CT HSSV',
  'Phòng KH-TC',
  'Khoa / Viện',
  'Phòng HC-TH',
];

export const ACCESS_SCOPES = [
  { value: 'ALL', label: 'Toàn trường ĐH Vinh' },
  { value: 'PHONG_DAO_TAO', label: 'Phòng Đào tạo' },
  { value: 'PHONG_CT_HSSV', label: 'Phòng CT HSSV' },
  { value: 'PHONG_KH_TC', label: 'Phòng KH-TC' },
  { value: 'KHOA_VIEN', label: 'Khoa / Viện' },
  { value: 'ADMIN_ONLY', label: 'Chỉ Ban Giám hiệu & Quản trị' },
];

export const QUICK_SUGGESTIONS = [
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
];

export const DEMO_USERS = [
  {
    id: 'usr-1',
    fullName: 'Minh Anh',
    initials: 'MA',
    email: 'minh.anh@knowdesk.vn',
    title: 'Quản trị hệ thống ĐH Vinh',
    role: 'ADMIN',
    roleLabel: 'Quản trị viên',
    department: 'Ban Giám hiệu',
    status: 'ACTIVE',
    lastActive: 'Đang hoạt động',
  },
  {
    id: 'usr-2',
    fullName: 'Lan Phương',
    initials: 'LP',
    email: 'lan.phuong@knowdesk.vn',
    title: 'Chuyên viên quản lý tri thức',
    role: 'KNOWLEDGE_MANAGER',
    roleLabel: 'Quản lý tri thức',
    department: 'Phòng Đào tạo',
    status: 'ACTIVE',
    lastActive: '15 phút trước',
  },
  {
    id: 'usr-3',
    fullName: 'Hoàng Nam',
    initials: 'HN',
    email: 'hoang.nam@knowdesk.vn',
    title: 'Chuyên viên đào tạo',
    role: 'EMPLOYEE',
    roleLabel: 'Cán bộ / Giảng viên',
    department: 'Phòng Đào tạo',
    status: 'ACTIVE',
    lastActive: '1 giờ trước',
  },
  {
    id: 'usr-4',
    fullName: 'Thu Hà',
    initials: 'TH',
    email: 'thu.ha@knowdesk.vn',
    title: 'Chuyên viên công tác HSSV',
    role: 'EMPLOYEE',
    roleLabel: 'Cán bộ / Giảng viên',
    department: 'Phòng CT HSSV',
    status: 'ACTIVE',
    lastActive: 'Hôm qua',
  },
  {
    id: 'usr-5',
    fullName: 'Quốc Bảo',
    initials: 'QB',
    email: 'quoc.bao@knowdesk.vn',
    title: 'Chuyên viên tài chính',
    role: 'EMPLOYEE',
    roleLabel: 'Cán bộ / Giảng viên',
    department: 'Phòng KH-TC',
    status: 'INACTIVE',
    lastActive: '5 ngày trước',
  },
];

export const INITIAL_DOCUMENTS = [
  {
    id: 'doc-1',
    documentCode: '134/KH-ĐHV',
    documentType: 'Kế hoạch',
    title: 'Kế hoạch tổ chức đăng ký học, xử lý học vụ, nộp tiền và xuất hóa đơn điện tử học kỳ II năm học 2026 - 2027',
    originalFilename: 'Tổ chức đăng ký học và thu học phí học kỳ II_2026-2027 - ( Đã Ký ).pdf',
    category: 'Kế hoạch',
    summary:
      'Hướng dẫn quy trình 5 bước đăng ký học và thanh toán học phí qua mã QR (không nộp tiền trước), kiểm tra nợ học phí cũ, lịch đăng ký từng khóa và xuất hóa đơn điện tử học kỳ II năm học 2026 - 2027.',
    issuingBody: 'Trường Đại học Vinh',
    issuedDate: '2026-11-11',
    effectiveFrom: '2026-11-15',
    effectiveTo: '2027-01-24',
    validityNote: '15/11/2026 – 24/01/2027 (Học kỳ II năm học 2026 - 2027)',
    validityStatus: 'ACTIVE',
    validityLabel: 'Còn hiệu lực',
    signer: 'PGS. TS. Trần Bá Tiến',
    recipients: 'Các đơn vị đào tạo; Các đơn vị liên quan',
    updatedAt: '18/12/2026',
    status: 'INDEXED',
    source: 'Tải lên trực tiếp',
    accessScope: 'ALL',
    fileSize: '699 KB',
    ocrUsed: false,
    citationCount: 28,
    sections: [
      {
        id: 'sec-1-1',
        location: 'Trang 1 · Mục I',
        heading: 'Quy trình đăng ký học và thanh toán học phí',
        content:
          'Sinh viên không nộp tiền trước vào tài khoản đăng ký học mà thực hiện 5 bước: chuẩn bị tiền trong tài khoản ngân hàng, kiểm tra và hoàn tất nợ cũ tại Nghĩa vụ tài chính, đăng ký học phần, xác nhận thông tin xuất hóa đơn và quét mã QR thanh toán.',
      },
      {
        id: 'sec-1-2',
        location: 'Trang 2 · Mục II',
        heading: 'Kế hoạch thời gian đăng ký học và xử lý học vụ',
        content:
          'Thời gian triển khai đăng ký học và xử lý đơn học vụ kéo dài từ 15/11/2026 đến 24/01/2027 theo từng khóa đào tạo tại Trường Đại học Vinh.',
      },
    ],
  },
  {
    id: 'doc-2',
    documentCode: '207/TB-ĐHV',
    documentType: 'Thông báo',
    title: 'Thông báo kế hoạch tổ chức thi Đánh giá năng lực ngoại ngữ chính quy đợt 3 năm học 2026 - 2027',
    originalFilename: 'Thong bao lich thi chung chi B1 chinh quy dot 3 2026.2027 (đã ký).pdf',
    category: 'Thông báo',
    summary:
      'Trường Đại học Vinh thông báo kế hoạch tổ chức thi Đánh giá năng lực ngoại ngữ cho sinh viên chính quy đợt 3 với mốc đăng ký dự thi, lệ phí và lịch thi chi tiết.',
    issuingBody: 'Trường Đại học Vinh',
    issuedDate: '2026-11-20',
    effectiveFrom: '2026-11-20',
    effectiveTo: '2027-02-28',
    validityNote: '20/11/2026 – 28/02/2027',
    validityStatus: 'ACTIVE',
    validityLabel: 'Còn hiệu lực',
    signer: 'PGS. TS. Trần Bá Tiến',
    recipients: 'Các khoa/viện đào tạo; Sinh viên chính quy',
    updatedAt: '18/12/2026',
    status: 'INDEXED',
    source: 'Tải lên trực tiếp',
    accessScope: 'ALL',
    fileSize: '589 KB',
    ocrUsed: false,
    citationCount: 19,
    sections: [
      {
        id: 'sec-2-1',
        location: 'Trang 1 · Mục 1',
        heading: 'Đối tượng và lịch tổ chức thi đánh giá năng lực ngoại ngữ',
        content:
          'Sinh viên hệ chính quy Trường Đại học Vinh đăng ký dự thi chứng chỉ ngoại ngữ bậc 3 (B1) trực tuyến trên Cổng thông tin sinh viên và hoàn thành lệ phí theo đúng thời hạn thông báo.',
      },
    ],
  },
  {
    id: 'doc-3',
    documentCode: '03/HD-ĐT',
    documentType: 'Hướng dẫn',
    title: 'Hướng dẫn đăng ký và thanh toán lệ phí thi chứng chỉ ngoại ngữ',
    originalFilename: 'Hướng dẫn đăng ký và thanh toán lệ phí thi chứng chỉ ngoại ngữ.pdf',
    category: 'Hướng dẫn',
    summary:
      'Hướng dẫn 5 bước đăng ký dự thi và thanh toán lệ phí thi chứng chỉ ngoại ngữ trực tuyến qua Cổng thông tin sinh viên và quét mã QR ngân hàng.',
    issuingBody: 'Phòng Đào tạo — Trường Đại học Vinh',
    issuedDate: '2026-11-22',
    effectiveFrom: null,
    effectiveTo: null,
    validityNote: 'Không thời hạn',
    validityStatus: 'NO_EXPIRY',
    validityLabel: 'Không thời hạn',
    signer: 'Trưởng phòng Đào tạo',
    recipients: 'Sinh viên; Phòng Đào tạo; Phòng KH-TC',
    updatedAt: '18/12/2026',
    status: 'INDEXED',
    source: 'Tải lên trực tiếp',
    accessScope: 'PHONG_DAO_TAO',
    fileSize: '3.3 MB',
    ocrUsed: false,
    citationCount: 14,
    sections: [
      {
        id: 'sec-3-1',
        location: 'Trang 1 · Mục 1',
        heading: 'Quy trình 5 bước đăng ký và nộp lệ phí thi',
        content:
          'Sinh viên đăng nhập Cổng thông tin sinh viên, chọn đăng ký dự thi chứng chỉ ngoại ngữ, kiểm tra thông tin xuất hóa đơn và quét mã QR để hoàn tất lệ phí.',
      },
    ],
  },
  {
    id: 'doc-4',
    documentCode: '45/QĐ-ĐHV',
    documentType: 'Quyết định',
    title: 'Quy chế quản lý tài chính và định mức chi tiêu nội bộ Trường Đại học Vinh',
    originalFilename: 'Quy_che_chi_tieu_noi_bo_DHV_2026.docx',
    category: 'Quyết định',
    summary:
      'Quy định thẩm quyền phê duyệt dự toán, thanh quyết toán kinh phí và định mức chi tiêu hành chính áp dụng cho các đơn vị thuộc Trường Đại học Vinh.',
    issuingBody: 'Trường Đại học Vinh',
    issuedDate: '2026-01-15',
    effectiveFrom: '2026-02-01',
    effectiveTo: '2027-12-31',
    validityNote: '01/02/2026 – 31/12/2027',
    validityStatus: 'ACTIVE',
    validityLabel: 'Còn hiệu lực',
    signer: 'Hiệu trưởng Trường Đại học Vinh',
    recipients: 'Ban Giám hiệu; Phòng KH-TC; Thủ trưởng các đơn vị',
    updatedAt: '12/12/2026',
    status: 'INDEXED',
    source: 'Tải lên trực tiếp',
    accessScope: 'ADMIN_ONLY',
    fileSize: '1.2 MB',
    ocrUsed: false,
    citationCount: 6,
    sections: [
      {
        id: 'sec-4-1',
        location: 'Trang 1 · Điều 3',
        heading: 'Thẩm quyền duyệt dự toán và miễn giảm học phí',
        content:
          'Phòng Kế hoạch - Tài chính phối hợp Phòng Công tác Học sinh sinh viên tổng hợp hồ sơ miễn giảm học phí và trình Ban Giám hiệu phê duyệt theo quy định hiện hành.',
      },
    ],
  },
  {
    id: 'doc-sports-demo',
    documentCode: '',
    documentType: 'Thông báo',
    title: 'Kết quả giải thể thao Công đoàn năm học 2026 - 2027 (Dữ liệu mô phỏng kiểm thử UI)',
    originalFilename: 'ket_qua_giai_the_thao_cong_doan_mock.pdf',
    category: 'Thông báo',
    summary:
      'Bảng tổng hợp kết quả thi đấu giải thể thao Công đoàn gồm các môn Cầu lông và Bóng chuyền (fixture giả lập kiểm thử giao diện tiêu đề lỗi cũ và khoảng ngày trống).',
    issuingBody: '',
    issuedDate: null,
    effectiveFrom: null,
    effectiveTo: null,
    validityNote: '',
    validityMode: 'UNKNOWN',
    validityStatus: 'UNKNOWN',
    validityLabel: 'Chưa rõ thời hạn',
    workflowStatus: 'PUBLISHED',
    reviewStatus: 'NEEDS_REVIEW',
    versionNumber: 1,
    activeIndexVersion: 1,
    signer: null,
    recipients: 'Các Công đoàn bộ phận trực thuộc',
    updatedAt: '31/12/2026',
    status: 'INDEXED',
    source: 'Dữ liệu mô phỏng kiểm thử',
    accessScope: 'ALL',
    fileSize: '420 KB',
    ocrUsed: true,
    citationCount: 0,
    sections: [
      {
        id: 'sec-sport-1',
        location: 'Trang 1 · Mục 1',
        heading: 'Môn Cầu lông — Đơn nam và Đôi nam nữ',
        content:
          'Cột dữ liệu: STT | Môn | Nội dung | Giải | Đơn vị\n[Dòng 1] 1 | Cầu lông | Đơn nam | Nhất | Đội số 1\n[Dòng 2] 2 | Cầu lông | Đơn nam | Ba | Đội số 4',
        sourceKind: 'TABLE_ROW',
        pageNumber: 1,
      },
      {
        id: 'sec-sport-2',
        location: 'Trang 2 · Mục 1',
        heading: '2',
        content:
          '2 Cầu lông Đơn nam Ba Đội số 4\n3 Bóng chuyền Nam Nhì Đội số 2\n4 Bóng bàn Đơn nữ Nhất Đội số 7',
        sourceKind: 'OCR_TEXT',
        pageNumber: 2,
      },
      {
        id: 'sec-sport-3',
        location: 'Trang 3 · Mục 1',
        heading: '3',
        content:
          'Nội dung tiếp theo trang 3: trao giải toàn đoàn và bế mạc giải thể thao Công đoàn.',
        sourceKind: 'OCR_TEXT',
        pageNumber: 3,
      },
      {
        id: 'sec-sport-4',
        location: 'Trang 4 · Mục 1',
        heading: '2 Cầu lông Đơn nam Ba Đội số 4',
        content: 'Dữ liệu phụ lục tổng hợp điểm toàn đoàn sau 4 ngày thi đấu.',
        sourceKind: 'TABLE_ROW',
        pageNumber: 4,
      },
    ],
    mockRelations: {
      outgoing: [],
      incoming: [],
      counts: { outgoing: 0, incoming: 0, pendingReview: 0 },
    },
  },
  {
    id: 'doc-quy-che-100',
    documentCode: '100/QĐ-TEST',
    documentType: 'Quyết định',
    title:
      'Quy chế mẫu học phí, chuyên cần và thi lại gồm 100 mục (Dữ liệu mô phỏng kiểm thử cuộn độc lập & quan hệ)',
    originalFilename: '100_QD_TEST_quy_che_100_muc_mock.pdf',
    category: 'Quyết định',
    summary:
      'Văn bản giả lập 100 mục dài kèm quan hệ sửa đổi bởi 200/QĐ-TEST, 300/QĐ-TEST, 310/QĐ-TEST và thay thế tương lai 400/QĐ-TEST.',
    issuingBody: 'Trường Đại học Mẫu (Test)',
    issuedDate: '2024-01-01',
    effectiveFrom: '2024-01-01',
    effectiveTo: null,
    validityNote: 'Áp dụng từ 01/01/2024',
    validityMode: 'START_ONLY',
    validityStatus: 'ACTIVE',
    validityLabel: 'Còn hiệu lực',
    workflowStatus: 'PUBLISHED',
    reviewStatus: 'APPROVED',
    versionNumber: 1,
    activeIndexVersion: 1,
    signer: 'Nguyễn Văn Mẫu',
    recipients: 'Toàn thể sinh viên và đơn vị đào tạo (giả lập)',
    updatedAt: '31/12/2026',
    status: 'INDEXED',
    source: 'Dữ liệu mô phỏng kiểm thử',
    accessScope: 'ALL',
    fileSize: '2.4 MB',
    ocrUsed: false,
    citationCount: 8,
    sections: Array.from({ length: 100 }, (_, i) => {
      const n = i + 1;
      if (n === 2) {
        return {
          id: 'sec-100-2',
          location: 'Trang 1 · Điều 2',
          heading: 'Điều 2. Mức thu học phí theo tín chỉ đối với chương trình tiêu chuẩn (bản gốc 2024)',
          content:
            'Mức học phí áp dụng từ ngày 01/01/2024 là 400.000 đồng/tín chỉ. Lưu ý: khoản này được sửa đổi bởi 200/QĐ-TEST từ 01/01/2025 thành 450.000 đồng/tín chỉ.',
          sourceKind: 'EXTRACTED_TEXT',
          pageNumber: 1,
        };
      }
      if (n === 3) {
        return {
          id: 'sec-100-3',
          location: 'Trang 1 · Điều 3',
          heading: 'Điều 3. Giới hạn nghỉ học tối đa để được dự thi kết thúc học phần',
          content:
            'Sinh viên nghỉ tối đa 20% số tiết của học phần. (Đã được sửa đổi bởi 300/QĐ-TEST từ 01/01/2026 thành 15%.)',
          sourceKind: 'EXTRACTED_TEXT',
          pageNumber: 1,
        };
      }
      return {
        id: `sec-100-${n}`,
        location: `Trang ${Math.ceil(n / 4)} · Điều ${n}`,
        heading: `Điều ${n}. Quy định chi tiết về tổ chức giảng dạy, đánh giá học phần và xử lý ngoại lệ mục số ${n}`,
        content: `Nội dung chi tiết của Điều ${n} thuộc văn bản giả lập 100/QĐ-TEST phục vụ kiểm thử đọc modal lớn, tìm kiếm không dấu và cuộn độc lập 2 cột.\n- Khoản 1: Yêu cầu thực hiện đúng thời hạn đã thông báo.\n- Khoản 2: Ngoại lệ phải có xác nhận của đơn vị quản lý.`,
        sourceKind: 'EXTRACTED_TEXT',
        pageNumber: Math.ceil(n / 4),
      };
    }),
    mockRelations: {
      outgoing: [
        {
          id: 'rel-mock-out-1',
          sourceDocumentId: 'doc-quy-che-100',
          targetRawCode: '01/LUAT-TEST',
          relationType: 'BASIS',
          resolutionStatus: 'UNRESOLVED',
          approvalStatus: 'APPROVED',
          evidenceExcerpt: 'Căn cứ Luật giả lập số 01/LUAT-TEST.',
        },
      ],
      incoming: [
        {
          id: 'rel-mock-in-1',
          sourceDocumentId: 'doc-1',
          sourceDocumentCode: '200/QĐ-TEST',
          sourceTitle: 'Quyết định sửa đổi Điều 2 về học phí',
          targetDocumentId: 'doc-quy-che-100',
          targetClausePath: 'Điều 2',
          relationType: 'AMENDS',
          effectiveFrom: '2025-01-01',
          resolutionStatus: 'RESOLVED',
          approvalStatus: 'APPROVED',
          evidenceExcerpt: 'Sửa đổi Điều 2 Quyết định số 100/QĐ-TEST thành 450.000 đồng/tín chỉ.',
        },
        {
          id: 'rel-mock-in-2',
          sourceDocumentId: 'doc-2',
          sourceDocumentCode: '400/QĐ-TEST',
          sourceTitle: 'Quyết định thay thế toàn bộ (hiệu lực 01/01/2027)',
          targetDocumentId: 'doc-quy-che-100',
          targetScope: 'DOCUMENT',
          relationType: 'SUPERSEDES',
          effectiveFrom: '2027-01-01',
          resolutionStatus: 'RESOLVED',
          approvalStatus: 'PROPOSED',
          evidenceExcerpt: 'Thay thế toàn bộ Quyết định số 100/QĐ-TEST kể từ ngày 01/01/2027.',
        },
      ],
      counts: { outgoing: 1, incoming: 2, pendingReview: 1 },
    },
  },
];

export const INITIAL_CONVERSATIONS = [
  {
    id: 'conv-1',
    userId: 'usr-1',
    title: 'Quy trình đăng ký học & thanh toán học phí QR',
    updatedAt: 'Hôm nay, 14:20',
    messages: [
      {
        id: 'msg-1',
        role: 'user',
        text: 'Quy trình đăng ký học và thanh toán học phí trực tuyến qua mã QR gồm những bước nào?',
        createdAt: '14:20',
      },
      {
        id: 'msg-2',
        role: 'assistant',
        grounded: true,
        badgeLabel: 'Khớp trực tiếp văn bản Trường ĐH Vinh',
        lead: 'Sinh viên thực hiện theo quy trình 5 bước, không nộp tiền trước vào tài khoản đăng ký học.',
        summary: 'Theo Kế hoạch số 134/KH-ĐHV của Trường Đại học Vinh:',
        bullets: [
          'Bước 1: Chuẩn bị đủ số dư trong tài khoản ngân hàng (ứng dụng ngân hàng trên điện thoại).',
          'Bước 2: Kiểm tra và hoàn tất các khoản nợ học phí cũ tại mục Đăng ký → Nghĩa vụ tài chính.',
          'Bước 3: Đăng ký các học phần trên Cổng thông tin sinh viên và xác nhận thanh toán.',
          'Bước 4 & 5: Kiểm tra thông tin xuất hóa đơn điện tử (hoặc chọn Không lấy hóa đơn) và quét mã QR để hoàn tất thanh toán.',
        ],
        citations: [
          {
            docId: 'doc-1',
            docTitle: 'Kế hoạch tổ chức đăng ký học, xử lý học vụ, nộp tiền và xuất hóa đơn điện tử học kỳ II năm học 2026 - 2027',
            location: 'Trang 1 · Mục I',
            preview:
              '“Sinh viên không nộp tiền trước vào tài khoản đăng ký học mà thực hiện theo đúng thứ tự 5 bước...”',
            excerpt:
              'Sinh viên không nộp tiền trước vào tài khoản đăng ký học mà thực hiện 5 bước: chuẩn bị tiền trong tài khoản ngân hàng, kiểm tra và hoàn tất nợ cũ tại Nghĩa vụ tài chính, đăng ký học phần, xác nhận thông tin xuất hóa đơn và quét mã QR thanh toán.',
          },
        ],
        feedback: 'up',
        createdAt: '14:20',
      },
    ],
  },
];

export const DEFAULT_RAG_CONFIG = {
  topK: 5,
  scoreThreshold: 0.3,
  relativeScoreRatio: 0.72,
  maxContextChunks: 3,
  maxCitations: 3,
  temperature: 0.1,
  topP: 0.9,
  numCtx: 4096,
  maxBullets: 6,
  chunkMaxChars: 700,
  chunkOverlapChars: 120,
  ocrPdfDpi: 200,
};

export const INITIAL_SETTINGS = {
  dataSources: [
    {
      id: 'src-gdrive',
      name: 'Google Drive Trường ĐH Vinh',
      icon: 'cloud_done',
      available: false,
      connected: false,
      autoSync: false,
      statusLabel: 'Chưa khả dụng',
      description:
        'Tích hợp đồng bộ tự động Google Drive chưa khả dụng trong phiên bản đồ án. Vui lòng tải file trực tiếp tại mục Quản lý tài liệu.',
    },
    {
      id: 'src-notion',
      name: 'Cổng thông tin / Trang nội bộ ĐH Vinh',
      icon: 'article',
      available: false,
      connected: false,
      autoSync: false,
      statusLabel: 'Chưa khả dụng',
      description:
        'Tích hợp đồng bộ tự động cổng thông tin nội bộ chưa khả dụng trong phiên bản đồ án.',
    },
    {
      id: 'src-web',
      name: 'Website Trường Đại học Vinh (vinhuni.edu.vn)',
      icon: 'language',
      available: false,
      connected: false,
      autoSync: false,
      statusLabel: 'Chưa khả dụng',
      description:
        'Thu thập nội dung tự động từ trang thông tin công khai của nhà trường chưa khả dụng.',
    },
  ],
  aiBehavior: {
    strictness: 'strict', // 'strict' | 'flexible'
    tone: 'friendly', // 'friendly' | 'concise' | 'formal'
    alwaysShowCitations: true,
  },
  governance: {
    uploadPermission: 'leaders', // 'leaders' | 'all'
    remindStaleDocuments: true,
  },
  ragConfig: { ...DEFAULT_RAG_CONFIG },
  branding: {
    orgProfile: 'vinhuni',
    orgName: 'Trường Đại học Vinh',
    orgShortName: 'ĐH Vinh',
    assistantDisplayName: 'KnowDesk AI',
    orgDomainConfig: {},
  },
};
