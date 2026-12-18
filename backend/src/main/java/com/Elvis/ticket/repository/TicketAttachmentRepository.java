package com.Elvis.ticket.repository;

import com.Elvis.ticket.model.TicketAttachment;
import org.springframework.data.jpa.repository.JpaRepository;
import java.util.List;

public interface TicketAttachmentRepository extends JpaRepository<TicketAttachment, Long> {
    List<TicketAttachment> findByTicketId(Long ticketId);
    java.util.Optional<TicketAttachment> findByIdAndTicketId(Long id, Long ticketId);
} 