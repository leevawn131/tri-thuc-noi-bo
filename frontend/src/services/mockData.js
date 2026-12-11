// Dữ liệu demo mô phỏng cho giai đoạn phát triển Frontend độc lập (trước khi nối API Gateway).
// Khi chạy thực tế với Backend, đặt VITE_USE_MOCK_API=false trong file .env.

export const DOCUMENT_CATEGORIES = [
  'Đổi trả & Hoàn tiền',
  'Bảo hành',
  'Kịch bản tư vấn',
  'Nội bộ quản trị',
];

export const ACCESS_SCOPES = [
  { value: 'ALL', label: 'Toàn công ty' },
  { value: 'CSKH', label: 'Phòng CSKH' },
  { value: 'ADMIN_ONLY', label: 'Chỉ Quản trị & Trưởng nhóm' },
];

export const QUICK_SUGGESTIONS = [
  {
    label: 'Thời gian bảo hành',
    question: 'Thời gian bảo hành máy lọc không khí là bao lâu?',
  },
  {
    label: 'Hoàn tiền khi đang giao',
    question: 'Khách hàng hủy đơn khi đang giao thì hoàn tiền thế nào?',
  },
  {
    label: 'Kịch bản giao trễ',
    question: 'Kịch bản xin lỗi khách khi giao hàng trễ hẹn',
  },
];

export const DEMO_USERS = [
  {
    id: 'usr-1',
    fullName: 'Minh Anh',
    initials: 'MA',
    email: 'minh.anh@knowdesk.vn',
    title: 'Trưởng nhóm CSKH',
    role: 'ADMIN',
    roleLabel: 'Quản trị viên',
    department: 'CSKH',
    status: 'ACTIVE',
    lastActive: 'Đang hoạt động',
  },
  {
    id: 'usr-2',
    fullName: 'Lan Phương',
    initials: 'LP',
    email: 'lan.phuong@knowdesk.vn',
    title: 'Quản lý tri thức',
    role: 'KNOWLEDGE_MANAGER',
    roleLabel: 'Quản lý tri thức',
    department: 'CSKH',
    status: 'ACTIVE',
    lastActive: '15 phút trước',
  },
  {
    id: 'usr-3',
    fullName: 'Hoàng Nam',
    initials: 'HN',
    email: 'hoang.nam@knowdesk.vn',
    title: 'Nhân viên CSKH',
    role: 'EMPLOYEE',
    roleLabel: 'Nhân viên',
    department: 'CSKH',
    status: 'ACTIVE',
    lastActive: '1 giờ trước',
  },
  {
    id: 'usr-4',
    fullName: 'Thu Hà',
    initials: 'TH',
    email: 'thu.ha@knowdesk.vn',
    title: 'Chuyên viên tư vấn',
    role: 'EMPLOYEE',
    roleLabel: 'Nhân viên',
    department: 'Bán hàng',
    status: 'ACTIVE',
    lastActive: 'Hôm qua',
  },
  {
    id: 'usr-5',
    fullName: 'Quốc Bảo',
    initials: 'QB',
    email: 'quoc.bao@knowdesk.vn',
    title: 'Nhân viên kho vận',
    role: 'EMPLOYEE',
    roleLabel: 'Nhân viên',
    department: 'Vận hành',
    status: 'INACTIVE',
    lastActive: '5 ngày trước',
  },
];

export const INITIAL_DOCUMENTS = [
  {
    id: 'doc-1',
    title: 'Chính sách đổi trả & hoàn tiền 2026.pdf',
    category: 'Đổi trả & Hoàn tiền',
    updatedAt: '10/12/2026',
    status: 'INDEXED',
    source: 'Google Drive',
    accessScope: 'ALL',
    fileSize: '2.4 MB',
    ocrUsed: false,
    citationCount: 142,
    sections: [
      {
        id: 'sec-1-1',
        location: 'Trang 1 · Mục 1.1',
        heading: 'Thời hạn đổi trả tiêu chuẩn',
        content:
          'Khách hàng được đổi sản phẩm mới hoặc hoàn tiền miễn phí trong vòng 7 ngày kể từ ngày nhận hàng thành công, áp dụng cho toàn bộ đơn hàng mua tại cửa hàng và trực tuyến.',
      },
      {
        id: 'sec-1-2',
        location: 'Trang 3 · Mục 2.1',
        heading: 'Điều kiện sản phẩm nguyên vẹn',
        content:
          'Sản phẩm đổi trả cần còn nguyên tem niêm phong, đầy đủ phụ kiện đi kèm, hộp đựng ban đầu và chưa có dấu hiệu đã qua sử dụng hoặc hư hỏng do người dùng.',
      },
      {
        id: 'sec-1-3',
        location: 'Trang 5 · Mục 3.2',
        heading: 'Trường hợp mất hóa đơn giấy',
        content:
          'Trường hợp khách hàng thất lạc hóa đơn giấy, nhân viên CSKH thực hiện tra cứu mã đơn hàng qua số điện thoại đặt hàng hoặc tin nhắn SMS/Email xác nhận. Nếu khớp thông tin và còn trong hạn 7 ngày, khách hàng vẫn được đổi trả bình thường.',
      },
      {
        id: 'sec-1-4',
        location: 'Trang 7 · Mục 4.1',
        heading: 'Hủy đơn khi đang giao hàng',
        content:
          'Nếu khách hàng yêu cầu hủy đơn khi đơn hàng đang trên đường giao, nhân viên CSKH liên hệ đơn vị vận chuyển chuyển hoàn. Tiền đã thanh toán trực tuyến sẽ được hoàn về tài khoản gốc trong 3-5 ngày làm việc sau khi kho xác nhận nhận lại hàng.',
      },
    ],
  },
  {
    id: 'doc-2',
    title: 'Quy trình bảo hành thiết bị gia dụng.docx',
    category: 'Bảo hành',
    updatedAt: '08/12/2026',
    status: 'INDEXED',
    source: 'Tải lên trực tiếp',
    accessScope: 'ALL',
    fileSize: '1.8 MB',
    ocrUsed: false,
    citationCount: 98,
    sections: [
      {
        id: 'sec-2-1',
        location: 'Trang 2 · Mục 1.2',
        heading: 'Thời gian bảo hành máy lọc không khí & gia dụng',
        content:
          'Máy lọc không khí, robot hút bụi và các thiết bị điện gia dụng chính hãng được bảo hành 24 tháng đối với động cơ và 12 tháng đối với linh kiện điện tử tại tất cả trung tâm bảo hành ủy quyền.',
      },
      {
        id: 'sec-2-2',
        location: 'Trang 4 · Mục 2.3',
        heading: 'Kích hoạt bảo hành điện tử',
        content:
          'Khách hàng chỉ cần cung cấp số điện thoại mua hàng hoặc số seri trên thân máy để nhân viên CSKH kiểm tra thời hạn bảo hành điện tử mà không cần phiếu bảo hành giấy.',
      },
    ],
  },
  {
    id: 'doc-3',
    title: 'Bảng giá cước & thời gian giao hàng Q4.xlsx',
    category: 'Đổi trả & Hoàn tiền',
    updatedAt: '11/12/2026',
    status: 'PROCESSING',
    source: 'Google Drive',
    accessScope: 'CSKH',
    fileSize: '840 KB',
    ocrUsed: false,
    citationCount: 16,
    sections: [
      {
        id: 'sec-3-1',
        location: 'Trang tính 1 · Nội thành',
        heading: 'Thời gian giao hàng khu vực nội thành',
        content:
          'Đơn hàng đặt trước 14:00 tại Hà Nội và TP.HCM được giao trong ngày với phí tiêu chuẩn 25.000đ, miễn phí cho đơn từ 500.000đ.',
      },
    ],
  },
  {
    id: 'doc-4',
    title: 'Hướng dẫn xử lý ngoại lệ CSKH.docx',
    category: 'Kịch bản tư vấn',
    updatedAt: '05/12/2026',
    status: 'INDEXED',
    source: 'Notion nội bộ',
    accessScope: 'CSKH',
    fileSize: '1.1 MB',
    ocrUsed: false,
    citationCount: 74,
    sections: [
      {
        id: 'sec-4-1',
        location: 'Trang 2 · Mục 1.4',
        heading: 'Xác minh phiếu đổi trả không có hóa đơn gốc',
        content:
          'Khi tiếp nhận đổi trả không có hóa đơn gốc, nhân viên cần kiểm tra kỹ tem niêm phong của sản phẩm, đồng thời chụp lại màn hình tin nhắn xác nhận đơn hàng để đính kèm vào hệ thống trước khi bấm duyệt.',
      },
    ],
  },
  {
    id: 'doc-5',
    title: 'Kịch bản trả lời khiếu nại giao chậm.pdf',
    category: 'Kịch bản tư vấn',
    updatedAt: '01/12/2026',
    status: 'INDEXED',
    source: 'Tải lên trực tiếp (OCR)',
    accessScope: 'ALL',
    fileSize: '3.2 MB',
    ocrUsed: true,
    citationCount: 61,
    sections: [
      {
        id: 'sec-5-1',
        location: 'Trang 1 · Mục 1.1',
        heading: 'Mẫu câu xin lỗi khi giao hàng trễ hẹn',
        content:
          'Bước 1: Xin lỗi chân thành và nhận trách nhiệm trước, không đổ lỗi cho đối tác vận chuyển. Bước 2: Thông báo mốc thời gian giao dự kiến mới cụ thể trong vòng 24 giờ. Bước 3: Tặng mã giảm giá 50.000đ cho đơn hàng tiếp theo nếu trễ quá 48 giờ.',
      },
    ],
  },
  {
    id: 'doc-6',
    title: 'Chính sách thưởng KPI & ngân sách CSKH 2026.pdf',
    category: 'Nội bộ quản trị',
    updatedAt: '09/12/2026',
    status: 'INDEXED',
    source: 'Tải lên trực tiếp',
    accessScope: 'ADMIN_ONLY',
    fileSize: '1.5 MB',
    ocrUsed: false,
    citationCount: 9,
    sections: [
      {
        id: 'sec-6-1',
        location: 'Trang 2 · Mục 2.1',
        heading: 'Hạn mức phê duyệt hoàn tiền ngoại lệ của Trưởng nhóm',
        content:
          'Trưởng nhóm CSKH và Quản trị viên được phép duyệt hoàn tiền ngoại lệ tối đa 2.000.000đ/đơn hàng mà không cần chờ ký duyệt từ Phòng Tài chính. Mức thưởng KPI quý dựa trên tỷ lệ hài lòng CSAT >= 92%.',
      },
    ],
  },
];

export const INITIAL_CONVERSATIONS = [
  {
    id: 'conv-1',
    userId: 'usr-1',
    title: 'Mất hóa đơn giấy có đổi trả trong 7 ngày?',
    updatedAt: 'Hôm nay, 14:20',
    messages: [
      {
        id: 'msg-1',
        role: 'user',
        text: 'Khách hàng làm mất hóa đơn giấy nhưng còn tin nhắn xác nhận đơn hàng thì có được đổi trả sản phẩm trong 7 ngày không?',
        createdAt: '14:20',
      },
      {
        id: 'msg-2',
        role: 'assistant',
        grounded: true,
        badgeLabel: 'Khớp trực tiếp quy định công ty',
        lead: 'Có thể hỗ trợ đổi trả.',
        summary:
          'Khách hàng không bắt buộc phải có hóa đơn giấy nếu đáp ứng đủ 3 điều kiện sau:',
        bullets: [
          'Cung cấp được tin nhắn SMS hoặc email xác nhận đơn hàng có chứa mã đơn hợp lệ để nhân viên tra cứu trên hệ thống.',
          'Sản phẩm vẫn trong 7 ngày kể từ ngày nhận hàng, còn nguyên tem niêm phong và chưa qua sử dụng.',
          'Nhân viên chụp lại màn hình tin nhắn xác nhận và đính kèm vào phiếu đổi trả nội bộ.',
        ],
        citations: [
          {
            docId: 'doc-1',
            docTitle: 'Chính sách đổi trả & hoàn tiền 2026.pdf',
            location: 'Trang 5 · Mục 3.2',
            preview:
              '“Trường hợp thất lạc hóa đơn giấy, nhân viên tra cứu mã đơn qua SĐT hoặc tin nhắn xác nhận...”',
            excerpt:
              'Trường hợp khách hàng thất lạc hóa đơn giấy, nhân viên CSKH thực hiện tra cứu mã đơn hàng qua số điện thoại đặt hàng hoặc tin nhắn SMS/Email xác nhận. Nếu khớp thông tin đơn hàng và còn trong thời hạn 7 ngày, khách hàng vẫn được hưởng đầy đủ quyền lợi đổi trả.',
          },
          {
            docId: 'doc-4',
            docTitle: 'Hướng dẫn xử lý ngoại lệ CSKH.docx',
            location: 'Trang 2 · Mục 1.4',
            preview:
              '“Kiểm tra tem niêm phong và đính kèm ảnh chụp tin nhắn xác nhận vào phiếu đổi trả...”',
            excerpt:
              'Khi tiếp nhận đổi trả không có hóa đơn gốc, nhân viên cần kiểm tra kỹ tem niêm phong của sản phẩm, đồng thời chụp lại màn hình tin nhắn xác nhận đơn hàng để đính kèm vào hệ thống trước khi bấm duyệt.',
          },
        ],
        feedback: null,
        createdAt: '14:20',
      },
    ],
  },
  {
    id: 'conv-2',
    userId: 'usr-1',
    title: 'Thời hạn bảo hành máy lọc không khí',
    updatedAt: 'Hôm qua, 16:05',
    messages: [
      {
        id: 'msg-3',
        role: 'user',
        text: 'Thời gian bảo hành máy lọc không khí là bao lâu?',
        createdAt: '16:05',
      },
      {
        id: 'msg-4',
        role: 'assistant',
        grounded: true,
        badgeLabel: 'Khớp trực tiếp quy định công ty',
        lead: 'Bảo hành lên đến 24 tháng.',
        summary: 'Theo quy định bảo hành thiết bị gia dụng hiện hành:',
        bullets: [
          'Động cơ máy lọc không khí được bảo hành chính hãng 24 tháng.',
          'Các linh kiện điện tử đi kèm được bảo hành 12 tháng tại trung tâm ủy quyền.',
          'Khách hàng có thể tra cứu bảo hành điện tử bằng số điện thoại hoặc số seri trên thân máy.',
        ],
        citations: [
          {
            docId: 'doc-2',
            docTitle: 'Quy trình bảo hành thiết bị gia dụng.docx',
            location: 'Trang 2 · Mục 1.2',
            preview:
              '“Máy lọc không khí được bảo hành 24 tháng đối với động cơ và 12 tháng linh kiện điện tử...”',
            excerpt:
              'Máy lọc không khí, robot hút bụi và các thiết bị điện gia dụng chính hãng được bảo hành 24 tháng đối với động cơ và 12 tháng đối với linh kiện điện tử tại tất cả trung tâm bảo hành ủy quyền.',
          },
        ],
        feedback: 'up',
        createdAt: '16:05',
      },
    ],
  },
];

export const INITIAL_SETTINGS = {
  dataSources: [
    {
      id: 'src-gdrive',
      name: 'Google Drive công ty',
      icon: 'cloud_done',
      connected: true,
      autoSync: true,
      statusLabel: 'Đang đồng bộ tự động',
      pathLabel: 'Thư mục:',
      pathValue: '/CSKH/Quy-trinh-2026',
      lastSynced: '10 phút trước',
      description: '',
    },
    {
      id: 'src-notion',
      name: 'Trang Notion nội bộ',
      icon: 'article',
      connected: true,
      autoSync: true,
      statusLabel: 'Đã kết nối',
      pathLabel: 'Không gian:',
      pathValue: 'Cẩm nang vận hành',
      lastSynced: '2 giờ trước',
      description: '',
    },
    {
      id: 'src-web',
      name: 'Website & Trung tâm trợ giúp',
      icon: 'language',
      connected: false,
      autoSync: false,
      statusLabel: 'Chưa kết nối',
      pathLabel: '',
      pathValue: '',
      lastSynced: '',
      description: 'Đọc thêm các bài hướng dẫn công khai trên trang hỗ trợ khách hàng.',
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
};
