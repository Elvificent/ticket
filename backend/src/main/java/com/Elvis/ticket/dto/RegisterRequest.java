package com.Elvis.ticket.dto;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import lombok.Data;

/**
 * Public registration payload. Only these fields are accepted; any
 * client-supplied id/role/etc. is ignored, never honoured.
 */
@Data
@JsonIgnoreProperties(ignoreUnknown = true)
public class RegisterRequest {
    private String name;
    private String email;
    private String password;
}
